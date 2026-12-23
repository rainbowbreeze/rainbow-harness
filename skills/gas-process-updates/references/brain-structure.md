# GAS Knowledge Base (BRAIN) Structure

The `${BRAIN_ROOT_PATH}/` directory is the central source of truth for the GAS. All paths must be resolved from `${BRAIN_ROOT_PATH}/`.

## Directory Map
- `${BRAIN_ROOT_PATH}/fornitori/`: One `.md` file per supplier using `<path-to-skill>/assets/template-fornitore.md`.
- `${BRAIN_ROOT_PATH}/membri/`:
  - One `.md` file per member using `<path-to-skill>/assets/template-membro.md`.
  - `referenti.md`: A matrix mapping members to suppliers.
- `${BRAIN_ROOT_PATH}/ordini/`:
  - `correnti.json`: Active orders (Open, Waiting for Delivery, Problems).
  - `storico.json`: Archived list of all past orders.
- `${BRAIN_ROOT_PATH}/bulletin/`:
  - `YYYY-MM-DD-bulletin.md`: Daily public-facing bulletins containing order status and news, without internal AI operational details.

## Update Rules
1. **Suppliers**: Updates based on email feedback (quality, logistics).
2. **Orders**: New emails triggering status changes must update the JSON first.
3. **Redundancy**: Critical problems must be noted in BOTH `${BRAIN_ROOT_PATH}/ordini/correnti.json` AND the specific supplier's `.md` file.
