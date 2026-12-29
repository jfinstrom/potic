# PTIC Terminal — Price of Tea in China

A deadpan, financial-terminal web app built for **GitHub Pages** that tracks the daily price of tea in China across 8 authentic varieties, multiple weight units (`kg`, `500g Jin / 斤`, `357g Pu-erh cake`, `100g`, `lb`, `oz`, `tonne`, `cup`), and 5 currencies (`USD`, `CNY`, `EUR`, `GBP`, `JPY`).

Designed to be dropped as a link whenever someone posts complete off-topic nonsense on the internet.

> *"What does that have to do with the price of tea in China?"*
> — Tea in China (`PTIC`) is currently updated daily with live FX and direct-from-China export basket prices.

---

## Features

- **Institutional Terminal Aesthetic**: Dark terminal mode by default, toggleable Light "Financial Broadsheet" theme, and Western (`▲ Green / ▼ Red`) vs. Shanghai Stock Exchange (`▲ Red / ▼ Green`) color conventions.
- **8 Varieties + Composite Index (`PTIC`)**:
  - `XHLJ` West Lake Longjing (`西湖龙井`)
  - `YNPS` Yunnan Raw Pu-erh (`云南生普`)
  - `YNPR` Yunnan Ripe Pu-erh (`云南熟普`)
  - `AXTG` Anxi Tieguanyin (`安溪铁观音`)
  - `WYDH` Wuyi Da Hong Pao (`武夷大红袍`)
  - `FDBH` Fuding Silver Needle (`福鼎白毫银针`)
  - `DNHG` Yunnan Dian Hong (`云南滇红`)
  - `MLHC` Fuzhou Jasmine Pearls (`福州茉莉花茶`)
- **Deep-Link Relevance Audit Banner**: Pass query parameters to roast any specific tangent live:
  ```text
  https://tpotic.xyz/?topic=fish&tangent=motorcycles&variety=XHLJ&unit=kg&currency=USD
  ```
  Supported aliases: `topic`/`about`, `tangent`/`said`/`point`, `variety` (ticker), `unit` (`kg`, `jin`, `cake`, `100g`, `lb`, `oz`, `tonne`, `cup`), `currency` (`USD`, `CNY`, `EUR`, `GBP`, `JPY`).
  All user-provided URL parameters are length-capped and rendered via `textContent` (XSS-safe).
- **One-Click Comeback Generator**: Generate and copy plain-text replies, shareable deep links, or Reddit/Discord markdown.
- **Dynamic Link Previews**: The daily GitHub Action updates `og:description`, `twitter:description`, and `assets/og-card.svg` with today's live composite price.
- **Zero Build Step & Stdlib-Only Updater**: Pure HTML/CSS/JS frontend and a zero-dependency Python 3 updater script.

---

## Data Methodology

1. **Foreign Exchange**: Daily official reference rates (`USD → CNY, EUR, GBP, JPY`) fetched from the keyless [Frankfurter API](https://api.frankfurter.dev/), with jsDelivr currency-api CDN and cached-rate fallbacks.
2. **Chinese Tea Spot Basket**: Daily median/trimmed-mean USD/kg prices parsed from direct-from-China Shopify collection endpoints (`yunnansourcing.com`). Net tea weight is parsed strictly from variant/product titles (never shipping `grams`), excluding samplers and teaware.
3. **Resilience**: If an upstream collection is temporarily unreachable, the script preserves the last known CNY/kg spot price adjusted by today's live FX rate and labels provenance transparently in the UI.
4. **Initial History**: On day one, `--seed-history` backfills 89 prior days converging onto day one's real live prices (marked `"seeded": true` in `data/history.json`). Every subsequent daily run appends real captured quotes (`"seeded": false`).

---

## Deploy to GitHub Pages

1. Create a new GitHub repository and push this directory:
   ```bash
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```
2. **Enable GitHub Pages**:
   - Go to **Settings → Pages**
   - Under **Build and deployment**, set **Source** to **Deploy from a branch**
   - Select branch **`main`** and folder **`/ (root)`**, then click **Save**
3. **Enable Automated Daily Updates**:
   - Go to **Settings → Actions → General**
   - Under **Workflow permissions**, select **Read and write permissions**, then click **Save**
   - Optionally trigger **Actions → Update Price of Tea in China → Run workflow** once to test immediately
   - From then on, the workflow runs daily at **01:00 UTC (09:00 AM China Standard Time)**
4. **Custom Domain (`tpotic.xyz` via Namecheap)**:
   The repo includes a root `CNAME` file set to `tpotic.xyz`. In **Namecheap → Domain List → Manage `tpotic.xyz` → Advanced DNS**, remove any default parking/redirect records for `@` or `www` and add:

   | Type | Host | Value | TTL |
   | :--- | :--- | :--- | :--- |
   | `A Record` | `@` | `185.199.108.153` | Automatic |
   | `A Record` | `@` | `185.199.109.153` | Automatic |
   | `A Record` | `@` | `185.199.110.153` | Automatic |
   | `A Record` | `@` | `185.199.111.153` | Automatic |
   | `AAAA Record` *(optional)* | `@` | `2606:50c0:8000::153` | Automatic |
   | `AAAA Record` *(optional)* | `@` | `2606:50c0:8001::153` | Automatic |
   | `AAAA Record` *(optional)* | `@` | `2606:50c0:8002::153` | Automatic |
   | `AAAA Record` *(optional)* | `@` | `2606:50c0:8003::153` | Automatic |
   | `CNAME Record` | `www` | `<your-github-username>.github.io` | Automatic |

   Then in GitHub **Settings → Pages**:
   - Confirm **Custom domain** shows `tpotic.xyz` and DNS check passes
   - Enable **Enforce HTTPS** once GitHub finishes provisioning the TLS certificate

---

## Local Development

```bash
# Refresh data (use --seed-history only for initial 90-day backfill)
python scripts/update_prices.py

# Serve locally (avoid file:// so fetch('data/latest.json') works)
python -m http.server 8765
```
Open `http://localhost:8765` or `http://localhost:8765/?topic=fish&tangent=motorcycles`.
