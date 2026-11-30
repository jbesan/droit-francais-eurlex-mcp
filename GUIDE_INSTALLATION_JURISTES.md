# Guide d'installation — Accès Légifrance, Judilibre & EUR-Lex (3 minutes)

Ce guide permet d'activer la consultation directe des textes officiels (**Légifrance**, **Judilibre** et **EUR-Lex**) dans **Claude Desktop**, **Antigravity** ou **GPT Work**, sans installation complexe.

---

## Étape 1 — Installer `uv` (une seule fois)

* **Sur Windows** : ouvrir **PowerShell** (menu Démarrer → taper `PowerShell`) et copier-coller :
  ```powershell
  irm https://astral.sh/uv/install.ps1 | iex
  ```
* **Sur Mac** : ouvrir **Terminal** et copier-coller :
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```
* Fermer puis rouvrir la fenêtre (et redémarrer l'application IA).

---

## Étape 2 — Coller la configuration dans votre outil IA

Remplacer `jbesan`, `<PISTE_CLIENT_ID>` et `<PISTE_CLIENT_SECRET>` par les valeurs transmises en formation.

### Option A — Claude Desktop
1. Ouvrir **Claude Desktop** → *Paramètres* → *Développeur* → **Modifier la configuration** (ouvre `claude_desktop_config.json`).
2. Coller le bloc ci-dessous, enregistrer, puis **quitter complètement et relancer Claude Desktop** :

```json
{
  "mcpServers": {
    "droit-francais": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/jbesan/droit-francais-eurlex-mcp",
        "droit-francais-mcp"
      ],
      "env": {
        "PISTE_CLIENT_ID": "<PISTE_CLIENT_ID>",
        "PISTE_CLIENT_SECRET": "<PISTE_CLIENT_SECRET>"
      }
    }
  }
}
```

### Option B — Antigravity
1. Ouvrir la configuration MCP d'Antigravity (`mcp_config.json`).
2. Coller exactement le **même bloc JSON** que pour Claude Desktop, enregistrer et recharger les serveurs MCP.

### Option C — GPT Work (Desktop)
1. Ouvrir le fichier de configuration local (`~/.codex/config.toml` sur Mac ou `%USERPROFILE%\.codex\config.toml` sur Windows).
2. Ajouter à la fin du fichier :

```toml
[mcp_servers.droit_francais]
command = "uvx"
args = [
  "--from",
  "git+https://github.com/jbesan/droit-francais-eurlex-mcp",
  "droit-francais-mcp"
]

[mcp_servers.droit_francais.env]
PISTE_CLIENT_ID = "<PISTE_CLIENT_ID>"
PISTE_CLIENT_SECRET = "<PISTE_CLIENT_SECRET>"
```

*(Note : dans ChatGPT Desktop, les outils locaux `stdio` fonctionnent en mode **Work / Codex**, pas dans l'onglet chat web standard.)*

---

## Étape 3 — Vérifier que tout fonctionne

Dans une nouvelle conversation, poser ces deux questions tests :
1. **Droit français** : *« Vérifie sur Légifrance le texte en vigueur de l'article 515-9 du Code civil. »*
2. **Droit européen** : *« Recherche sur EUR-Lex la directive (UE) 2024/1385 sur la lutte contre la violence à l'égard des femmes et affiche l'article 1er. »*

---

## Rappel déontologie & sécurité
* **Zéro donnée personnelle** : ne jamais saisir de nom réel, prénom rare ou détail identifiant d'une personne accompagnée dans une requête.
* **Confidentialité des clés** : ne pas partager les identifiants PISTE en dehors de l'équipe du CIDFF 64.
