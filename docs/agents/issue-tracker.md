# Issue tracker: Local Markdown

Issues for this repo live as markdown files in `.scratch/`, committed to git. Specs live in `docs/specs/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `docs/specs/<feature-slug>.md` (the current one is `docs/specs/wildfire-pipeline.md`)
- Implementation issues are one file per ticket at `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`, never a single combined tickets file
- Triage state is recorded as a `Status:` line near the top of each issue file (see `triage-labels.md` for the role strings)
- Comments and conversation history append to the bottom of the file under a `## Comments` heading

## Flujo por ticket

Un ticket, una rama, un PR hacia `main`.

1. Comprobar que los PRs de los tickets que lo bloquean estén mergeados. Crear la rama que indica el ticket desde `main` actualizado. Excepción: el 01 usa `feature/wildfire-pipeline`, que ya existe.
2. Implementar con commits pequeños. Sin `Co-Authored-By` ni otra atribución a Claude, tampoco en el PR.
3. Subir la rama y probar en Databricks. `scripts/run_notebook.py` ejecuta notebooks desde la rama subida a GitHub y deja la carpeta Git del workspace en esa rama; su uso está en el propio archivo. `DATABRICKS_HOST` sale de `.env`, que nunca se sube.
4. En el mismo PR, marcar los criterios cumplidos, actualizar `docs/como-funciona.md` con lo que cambió, actualizar también `docs/pruebas-manuales.md` si el PR agrega o cambia notebooks, y cambiar el ticket a `Status: resolved`. Lo que solo se pueda comprobar después del merge queda sin marcar y se anota en `## Comments`.
5. Abrir el PR. El usuario lo mergea con "Create a merge commit", para conservar los commits.

## When a skill says "publish to the issue tracker"

Create a new file under `.scratch/<feature-slug>/` (creating the directory if needed). Specs go to `docs/specs/<feature-slug>.md` instead.

## When a skill says "fetch the relevant ticket"

Read the file at the referenced path. The user will normally pass the path or the issue number directly.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a file with one **child** file per ticket.

- **Map**: `.scratch/<effort>/map.md` (the Notes / Decisions-so-far / Fog body).
- **Child ticket**: `.scratch/<effort>/issues/NN-<slug>.md`, numbered from `01`, with the question in the body. A `Type:` line records the ticket type (`research`/`prototype`/`grilling`/`task`); a `Status:` line records `claimed`/`resolved`.
- **Blocking**: a `Blocked by: NN, NN` line near the top. A ticket is unblocked when every file it lists is `resolved`.
- **Frontier**: scan `.scratch/<effort>/issues/` for files that are open, unblocked, and unclaimed; first by number wins.
- **Claim**: set `Status: claimed` and save before any work.
- **Resolve**: append the answer under an `## Answer` heading, set `Status: resolved`, then append a context pointer (gist + link) to the map's Decisions-so-far in `map.md`.
