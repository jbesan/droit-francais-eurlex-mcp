#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Client Python sans clé pour EUR-Lex (Office des publications de l'UE) :
- Recherche métadonnées / législation / jurisprudence CJUE via SPARQL CELLAR
- Consultation du texte intégral via négociation de contenu REST CELLAR (XHTML/HTML)

Aucune authentification requise (endpoints publics officiels de l'UE).
"""

from html.parser import HTMLParser
import logging
import re
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

SPARQL_ENDPOINT = "https://publications.europa.eu/webapi/rdf/sparql"
CELLAR_CELEX_URL = "https://publications.europa.eu/resource/celex/{celex}"
EURLEX_HTML_FALLBACK = "https://eur-lex.europa.eu/legal-content/{lang2}/TXT/HTML/?uri=CELEX:{celex}"
EURLEX_WEB_URL = "https://eur-lex.europa.eu/legal-content/{lang2}/TXT/?uri=CELEX:{celex}"

LANG3_TO_LANG2 = {
    "FRA": "FR",
    "ENG": "EN",
    "DEU": "DE",
    "ESP": "ES",
    "ITA": "IT",
    "NLD": "NL",
    "POR": "PT",
    "POL": "PL",
}

RESOURCE_TYPES = {
    "REG": "http://publications.europa.eu/resource/authority/resource-type/REG",
    "DIR": "http://publications.europa.eu/resource/authority/resource-type/DIR",
    "DEC": "http://publications.europa.eu/resource/authority/resource-type/DEC",
    "JUDG": "http://publications.europa.eu/resource/authority/resource-type/JUDG",
    "OPIN_AG": "http://publications.europa.eu/resource/authority/resource-type/OPIN_AG",
    "RECO": "http://publications.europa.eu/resource/authority/resource-type/RECO",
}

CELEX_PATTERN = re.compile(r"^[0-9CE][0-9]{4}[A-Z]{1,2}[0-9]{3,5}(?:\([0-9]+\))?$")


class _HTMLTextExtractor(HTMLParser):
    """Convertit un document XHTML/HTML EUR-Lex en texte lisible sans dépendance externe."""

    BLOCK_TAGS = {
        "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer", "blockquote", "dt", "dd",
    }
    SKIP_TAGS = {"script", "style", "head", "noscript"}

    def __init__(self) -> None:
        super().__init__()
        self._chunks: List[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and t in self.BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and t in self.BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in raw.splitlines()]
        cleaned: List[str] = []
        empty_run = 0
        for line in lines:
            if not line:
                empty_run += 1
                if empty_run <= 1:
                    cleaned.append("")
            else:
                empty_run = 0
                cleaned.append(line)
        return "\n".join(cleaned).strip()


def _escape_sparql_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()


def _extract_article(text: str, article: str) -> Optional[str]:
    """Extrait la section correspondant à un numéro d'article donné (ex. '1', '1er', '6', 'Article 6')."""
    art_num = re.sub(r"^(?:article|art\.?)\s*", "", article.strip(), flags=re.IGNORECASE)
    if art_num.lower() in {"1", "1er", "premier"}:
        art_pattern = r"(?:1(?:er)?|premier)"
    else:
        art_pattern = re.escape(art_num)
    # Cherche un titre de ligne "Article 6" / "Article premier" / "Article 6 bis"
    start_pattern = re.compile(
        rf"(?:^|\n)(Article\s+{art_pattern}(?:\b|\s|$).*)",
        flags=re.IGNORECASE,
    )
    match = start_pattern.search(text)
    if not match:
        return None

    start_idx = match.start(1)
    # Cherche le début de l'article suivant (ou d'un chapitre/section majeur)
    next_pattern = re.compile(
        r"\n(?:Article\s+(?:\d+[a-z\s]*|premier)(?:\n|$)|CHAPITRE\s+[IVXLCDM\d]+|CHAPTER\s+[IVXLCDM\d]+|SECTION\s+\d+)",
        flags=re.IGNORECASE,
    )
    next_match = next_pattern.search(text, pos=start_idx + len(match.group(1)))
    if next_match:
        return text[start_idx : next_match.start()].strip()
    return text[start_idx:].strip()


class EurLexAPI:
    """Client sans clé pour interroger EUR-Lex via les endpoints publics CELLAR."""

    def __init__(self, timeout: int = 30) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "DroitFrancaisEurLexMCP/1.3"})

    def _run_sparql(self, sparql_query: str) -> List[Dict[str, Any]]:
        resp = self.session.post(
            SPARQL_ENDPOINT,
            data={"query": sparql_query},
            headers={"Accept": "application/sparql-results+json"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
        return payload.get("results", {}).get("bindings", [])

    def search(
        self,
        query: str,
        resource_type: Optional[str] = None,
        language: str = "FRA",
        in_force_only: bool = False,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Recherche des actes UE ou décisions CJUE par mots-clés ou numéro CELEX."""
        lang3 = language.upper().strip()
        lang2 = LANG3_TO_LANG2.get(lang3, "FR")
        limit = max(1, min(int(limit), 30))
        q_clean = query.strip()

        filters: List[str] = []

        if CELEX_PATTERN.match(q_clean.upper()):
            celex_exact = _escape_sparql_string(q_clean.upper())
            celex_triple = (
                f'  ?work cdm:resource_legal_id_celex "{celex_exact}"^^xsd:string .\n'
                f'  BIND("{celex_exact}" AS ?celex)'
            )
            title_filter = ""
        else:
            celex_triple = "  ?work cdm:resource_legal_id_celex ?celex ."
            tokens = [re.sub(r"[^\w\-]", "", t) for t in re.split(r"\s+", q_clean)]
            tokens = [t for t in tokens if len(t) >= 3]
            if tokens:
                # Utilise l'index plein texte Virtuoso (bif:contains) pour éviter les timeouts
                bif_expr = " AND ".join(f"'{_escape_sparql_string(t)}'" for t in tokens[:5])
                title_filter = f'  ?title bif:contains "{bif_expr}" .'
            else:
                escaped = _escape_sparql_string(q_clean.lower())
                title_filter = f'  FILTER(CONTAINS(LCASE(STR(?title)), "{escaped}"))'

        type_triple = ""
        if resource_type:
            rt_key = resource_type.upper().strip()
            rt_uri = RESOURCE_TYPES.get(rt_key)
            if rt_uri:
                type_triple = f"  ?work cdm:work_has_resource-type <{rt_uri}> ."

        in_force_triple = ""
        if in_force_only:
            in_force_triple = '  ?work cdm:resource_legal_in-force "true"^^xsd:boolean .'

        if date_from:
            df = _escape_sparql_string(date_from)
            filters.append(f'FILTER(?date >= "{df}"^^xsd:date)')
        if date_to:
            dt = _escape_sparql_string(date_to)
            filters.append(f'FILTER(?date <= "{dt}"^^xsd:date)')

        filters_block = "\n  ".join(filters)

        sparql = f"""
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

SELECT DISTINCT ?celex ?title ?date ?inForce ?eli WHERE {{
{celex_triple}
{type_triple}
{in_force_triple}
  ?expr cdm:expression_belongs_to_work ?work ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/{lang3}> ;
        cdm:expression_title ?title .
{title_filter}
  OPTIONAL {{ ?work cdm:work_date_document ?date . }}
  OPTIONAL {{ ?work cdm:resource_legal_in-force ?inForce . }}
  OPTIONAL {{ ?work cdm:resource_legal_eli ?eli . }}
  {filters_block}
}}
ORDER BY DESC(?date)
LIMIT {limit}
""".strip()

        bindings = self._run_sparql(sparql)
        results: List[Dict[str, Any]] = []
        seen_celex = set()

        for row in bindings:
            celex = row.get("celex", {}).get("value", "")
            if not celex or celex in seen_celex:
                continue
            seen_celex.add(celex)
            results.append(
                {
                    "celex": celex,
                    "titre": row.get("title", {}).get("value", ""),
                    "date": row.get("date", {}).get("value"),
                    "en_vigueur": row.get("inForce", {}).get("value"),
                    "eli": row.get("eli", {}).get("value"),
                    "url_eurlex": EURLEX_WEB_URL.format(lang2=lang2, celex=celex),
                }
            )
        return results

    def consult(
        self,
        celex: str,
        language: str = "FRA",
        article: Optional[str] = None,
        max_chars: int = 25000,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """Récupère le texte intégral (ou un article ciblé) d'un document EUR-Lex via CELEX."""
        celex_clean = celex.strip().upper()
        lang3 = language.upper().strip()
        lang2 = LANG3_TO_LANG2.get(lang3, "FR")

        html_content: Optional[str] = None
        source_url = CELLAR_CELEX_URL.format(celex=celex_clean)

        # 1. Négociation de contenu CELLAR (officiel, rapide)
        resp = self.session.get(
            source_url,
            headers={
                "Accept": "application/xhtml+xml, text/html;q=0.9",
                "Accept-Language": lang3.lower(),
            },
            timeout=self.timeout,
            allow_redirects=True,
        )
        if resp.status_code == 200 and resp.text:
            resp.encoding = resp.encoding or "utf-8"
            html_content = resp.text
        else:
            # 2. Fallback HTML EUR-Lex direct
            fallback_url = EURLEX_HTML_FALLBACK.format(lang2=lang2, celex=celex_clean)
            resp2 = self.session.get(fallback_url, timeout=self.timeout, allow_redirects=True)
            resp2.raise_for_status()
            resp2.encoding = resp2.encoding or "utf-8"
            html_content = resp2.text

        parser = _HTMLTextExtractor()
        parser.feed(html_content)
        full_text = parser.get_text()

        extracted_article = None
        if article:
            extracted_article = _extract_article(full_text, article)
            if extracted_article:
                full_text = extracted_article

        total_chars = len(full_text)
        start = max(0, int(offset))
        end = start + max(1000, min(int(max_chars), 80000))
        chunk = full_text[start:end]
        truncated = end < total_chars

        return {
            "celex": celex_clean,
            "langue": lang3,
            "article_demande": article,
            "article_trouve": bool(extracted_article) if article else None,
            "url_eurlex": EURLEX_WEB_URL.format(lang2=lang2, celex=celex_clean),
            "total_caracteres": total_chars,
            "offset": start,
            "tronque": truncated,
            "prochain_offset": end if truncated else None,
            "texte": chunk,
        }
