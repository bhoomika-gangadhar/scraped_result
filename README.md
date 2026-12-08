# Global & India Content Consumption + Comments Analytics

Analyze content categories by viewership and multilingual audience comments across **YouTube, Instagram, and Facebook**, rolling up from **Prominent Countries → Continents → World**, with an interactive **Streamlit dashboard** and multi-sheet **Excel (`.xlsx`) exports**.

---

## How to Get a Free YouTube Data API v3 Key

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and sign in with a Google account.
2. Click the project selector at the top → **New Project** (e.g., `content-analytics`) → **Create**.
3. Go to **APIs & Services → Library**, search for **YouTube Data API v3**, click it, and press **Enable**.
4. Go to **APIs & Services → Credentials** → **+ Create Credentials** → **API key**.
5. Copy the generated key.
6. *(Recommended)* Click **Edit API key** → under **API restrictions**, select **Restrict key** → choose **YouTube Data API v3** → **Save**.

> **Free Quota:** Google gives **10,000 units/day** for free. Fetching trending charts (`videos.list`) costs ~1 unit per country, and fetching comment threads (`commentThreads.list`) costs ~1 unit per video—enough for ~20 countries × 25 videos + comments per day.

---

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` and add your keys:
- `YOUTUBE_API_KEY=...`
- `ANTHROPIC_API_KEY=...`
- `ANTHROPIC_MODEL=claude-haiku-5-5` *(lowest-cost Claude Haiku tier: $0.10 / 1M input, $0.50 / 1M output)*

---

## Usage

### 1. Quick Start with Demo Data (No API Keys Required)
```powershell
python -m src.pipeline demo
python -m src.pipeline export-excel
streamlit run app.py
```

### 2. Live YouTube Collection + Haiku Comment Analysis
```powershell
# Collect trending videos & top comments for India + global benchmark countries
python -m src.pipeline collect-youtube --countries IN,US,GB,BR,JP,NG,AU --max-videos 25 --max-comments 25

# Classify comments (multilingual sentiment, Hinglish/slang, intent) with Claude Haiku 5.5
python -m src.pipeline analyze-comments --max-comments 1000

# Export multi-sheet .xlsx report
python -m src.pipeline export-excel
```

### 3. Live Facebook & Instagram via Apify (No Facebook Account Needed)
1. In [Apify Console](https://console.apify.com/), go to **Settings → API & Integrations** and copy your Personal API token into `.env` as `APIFY_API_TOKEN=...`.
2. Edit target public India/Global pages and accounts in `config/apify_sources.json`, then run:
   ```powershell
   # Collect both Facebook & Instagram (or --platform facebook / --platform instagram)
   python -m src.pipeline collect-apify --platform all --max-posts 8 --max-comments 15

   # Analyze extracted FB & IG comments with Claude Haiku 5.5
   python -m src.pipeline analyze-comments --max-comments 500
   ```

### 4. Optional: Meta Graph API (`META_ACCESS_TOKEN`, for Pages You Manage)

1. Open [Meta for Developers](https://developers.facebook.com/) and sign in.
2. Go to **My Apps → Create App** (choose **Other → Business**).
3. Open the [Graph API Explorer](https://developers.facebook.com/tools/explorer/):
   - Select your **Meta App** on the right.
   - Under **User or Page**, click **Get User Access Token**.
   - Add permissions: `pages_show_list`, `pages_read_engagement`, `pages_read_user_content`.
   - *(Note: Reading third-party public pages you do not manage requires Meta App Review approval for **Page Public Content Access (PPCA)**.)*
   - Click **Generate Access Token** and approve the login prompt.
4. Copy the generated token into `.env` as `META_ACCESS_TOKEN=...` (the collector automatically resolves Page Access Tokens via `/me/accounts` for pages you manage).
5. Put real numeric Facebook Page IDs into `config/facebook_pages.json`, then run:
   ```powershell
   python -m src.pipeline collect-facebook --max-posts 20 --max-comments 25
   python -m src.pipeline analyze-comments --max-comments 1000
   ```

### 4. Import Instagram / Facebook Data (CSV Templates)
Use `data/templates/instagram_sample.csv`, `data/templates/facebook_sample.csv`, and `data/templates/facebook_comments_sample.csv`:
```powershell
python -m src.pipeline import-social --platform instagram --csv data/templates/instagram_sample.csv
python -m src.pipeline import-social --platform facebook --csv data/templates/facebook_sample.csv --comments-csv data/templates/facebook_comments_sample.csv
```
