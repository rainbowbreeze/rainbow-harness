# Shopping List CLI Quick Reference (`scripts/shopping.py`)

Always resolve `<path-to-skill>` dynamically relative to the installed skill directory and invoke with `python3 <path-to-skill>/scripts/shopping.py <command>`. Storage reads `${BRAIN_SHOPPINGLIST_PATH}` automatically.

| Action | Command (`python3 <path-to-skill>/scripts/shopping.py ...`) |
|---|---|
| Initialize `${BRAIN_SHOPPINGLIST_PATH}` | `init --json` |
| Batch catalog lookup | `lookup --query "<q1>" [--query "<q2>"] --json` |
| Add catalog product (catalog-only) | `catalog add --name "<name>" [--id --alias --brand --size --unit --aisle --store --price --price-unit --url --variant --ask-mode --notes] --json` |
| Update catalog product | `catalog update --item "<item>" [...fields...] [--sync-active] --json` |
| Add / remove URLs | `catalog url-add --item "<item>" --url "<spec>" [--sync-active] --json` / `catalog url-remove --item "<item>" --target "<url_or_label>" [--sync-active] --json` |
| Inspect / browse / delete catalog | `catalog get\|remove --item "<item>" --json` / `catalog list [--store S] [--aisle A] [--search Q] [--chat] --json` |
| Add catalog item to list | `list add --item "<item>" [--qty --variant --store --price --url --override --increment --set-qty] --json` |
| Add confirmed one-off item | `list add --one-off --name "<name>" [--qty --unit --aisle --store --price --url --notes] --json` |
| Update active entry | `list update --item "<item>" [--filter-store S] [--qty --add-qty --price --url --store --aisle --override --sync-catalog] --json` |
| Check / uncheck / remove | `list check\|uncheck\|remove --item "<item>" [--item ...] [--store S] [--all-matches] --json` |
| Show / re-render active list | `list show [--store S] [--aisle A] [--unchecked-only] [--chat] --json` / `list render --json` |
| Close shopping trip | `close [--except "<item>" ...] [--store S] [--checked-only] [--date YYYY-MM-DD] [--notes "..."] --json` |
| Inspect history | `history [--limit N] [--item Q] [--store S] --json` |
| Customize stores / aisles | `config show\|set-default-store --store S\|set-stores --store S ...\|set-aisles --aisle A ... --json` |
