# PharmaPulse

The BI Pharma dashboard as a live website: the Power BI pages plus a Stock page, the ML models inside their business pages,
the Rafik assistant on every page, and automatic sync with SQL Server. It runs on your own PC, with your own SQL Server.

## 1. Install and start

### 1.1 What you need (one time)

| Program | Version | Where |
|---|---|---|
| Windows | 10 or 11 | |
| SQL Server | 2017 or newer, any edition (Express and Developer are free) | https://www.microsoft.com/sql-server/sql-server-downloads |
| SSMS (optional, to look at the data) | any | https://aka.ms/ssms |
| ODBC Driver for SQL Server | 17 or 18 (often already installed with SSMS) | https://aka.ms/odbc18 |
| Python | 3.11 or newer, with "Add python.exe to PATH" ticked | https://www.python.org/downloads/ |
| Node.js | 20.19 or newer | https://nodejs.org |
| Git | any | https://git-scm.com |

### 1.2 The five steps

1. **Get the code**

       git clone https://github.com/mohamed0barhoomi/Pharma_Pulse.git
       cd Pharma_Pulse
       git checkout projet-final-na9es-hana

2. **Create your settings file**: copy `.env.example` to `.env` (same folder) and open `.env` with Notepad.
   - `SQL_SERVER=` : the name of **your** SQL Server, exactly as you type it in the "Server name" box of SSMS
     (for example `localhost`, `localhost\SQLEXPRESS` or `(localdb)\MSSQLLocalDB`).
   - Leave `SQL_USER=` and `SQL_PASSWORD=` empty if SSMS connects with "Windows Authentication" (the usual case).
     Fill them only if you sign in with a SQL Server login and password.
   - `.env` is never sent to GitHub. Do not share it.

3. **Get the data pack** (see 1.3) and put it in the folder `database/data`.

4. **Create the databases**: double-click **`setup_database.bat`**. In about one minute it creates the three databases
   on your SQL Server, loads the data, adds the relationships and the read-only user, and checks that every table is
   identical to the original. It prints `identical to the data pack` for each database.

5. **Start the platform**: double-click **`start.bat`**. The first start installs the Python packages and builds the
   website (a few minutes, one time). Then it opens http://localhost:8000. Keep the black window open; close it to stop.
   - First visit: the site asks you to **choose a password** (8 characters or more). After that it asks for it at sign-in.
   - To forget the password: stop the site, delete `backend/data/auth.json`, start again.

Rafik (the assistant) needs a Claude API key: see part 2. Everything else works without it.

### 1.3 Database

The platform reads three SQL Server databases. Nothing is tied to one PC: the server, the login and the database names
are read from `.env`.

| Name in `.env` | Default name | Content |
|---|---|---|
| `DB_SALES` | `DW_Sale_Vente` | sales warehouse: 7 tables, 6 relationships, 1 view |
| `DB_PAYMENTS` | `DW_Payment` | payments warehouse: 6 tables, 5 relationships |
| `DB_STAGING` | `SA_DB_Pharma` | staging data: 11 tables, 12 relationships, 7 views |

Files in the folder `database/`:

| File | What it does |
|---|---|
| `sql/00_create_databases.sql` | creates the three empty databases |
| `sql/10_`, `20_`, `30_..._tables.sql` | tables, primary keys, default values, checks, indexes |
| `sql/11_`, `21_`, `31_..._relationships.sql` | foreign keys and views (run after the data is loaded) |
| `sql/90_readonly_user.sql` | the read-only user the website reads through |
| `manifest.json` | the list of tables with their number of rows and a fingerprint, used to check the load |
| `data/` | the **data pack**: one compressed file per table (276,229 rows, about 7 MB) |

**The data pack is not on GitHub**, because it holds real business data of a company. Ask the project owner for
`pharmapulse-data.zip` and unzip it so that you get `database/data/sales`, `database/data/payments` and `database/data/staging`.

Commands (in a terminal opened in the project folder; `setup_database.bat` accepts the same options):

    python tools/setup_database.py            create and load the three databases
    python tools/setup_database.py --check    change nothing, only say if the databases match the data pack
    python tools/setup_database.py --rebuild  delete the databases created by this tool, then create them again

Safety: a database that already exists and was not created by this tool is **never changed and never deleted**. If the
names are already used on your server, choose other names in `.env` (`DB_SALES`, `DB_PAYMENTS`, `DB_STAGING`).

For the project owner only: `python tools/export_database.py` writes the SQL scripts and the data pack again from the
databases named in `.env`. It only reads SQL Server.

### 1.4 If something goes wrong

| Message | What to do |
|---|---|
| `cannot connect to SQL Server` | Check `SQL_SERVER` in `.env` (same text as in SSMS). Check that the service "SQL Server" is running (Windows, Services). |
| `No SQL Server ODBC driver is installed` | Install "ODBC Driver 18 for SQL Server" (link in 1.1). |
| `Login failed for user` | Empty `SQL_USER` and `SQL_PASSWORD` to use your Windows account, or correct them. |
| `CREATE DATABASE permission denied` | Your SQL Server account must be an administrator of the server (it is, if you installed SQL Server yourself). |
| `the data pack is missing` | Do step 3. |
| `... already exist(s) ... and was not created by this tool` | You already have these databases. Start the platform, or choose other names in `.env`. |
| The site shows "data unavailable" | SQL Server is stopped, or `.env` was changed: run `setup_database.bat --check`. |
| `Python 3.11 or newer is needed` / `Node.js is needed` | Install the program (1.1), close the window, start again. |
| Port 8000 is busy | Close the other program, or type `set PHARMA_PORT=8010` before `start.bat`. |

### 1.5 Without the .bat files (any system)

    python -m venv .venv
    .venv\Scripts\activate            (macOS / Linux: source .venv/bin/activate)
    pip install -r backend/requirements.txt
    python tools/setup_database.py
    cd frontend && npm install && npm run build && cd ..
    cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

On macOS or Linux, SQL Server runs in Docker: set `SQL_SERVER=localhost,1433`, `SQL_USER=sa` and `SQL_PASSWORD=` (your
password) in `.env`, and install the Microsoft ODBC driver for your system.

## 2. Rafik key

Open the file **`.env`** (in this folder) with Notepad and paste your Claude API key after `ANTHROPIC_API_KEY=`:

    ANTHROPIC_API_KEY=sk-ant-...

Save. Rafik works at once, no restart. The model is `claude-haiku-5-5` (line `RAFI9_MODEL`).
Never share `.env`. Rafik sends your question and the figures it needs to the Claude service; nothing else leaves the PC (except the sentences Rafik says aloud with his natural voice, see "Rafik's voice").

### Rafik's voice

Rafik listens and speaks. The voice code was written for this platform (`frontend/src/voice.ts`, `backend/app/voice/`).

**What you can do**

- **Microphone button** (speech to text): speak, the sentence is written in the question box after each pause. Correct it if needed, then press Enter.
- **Green button** (speech to speech): a voice conversation. Rafik listens, checks the data, answers aloud, then listens again. Tap the circle to interrupt him; say "stop" or "au revoir" to finish.
- **Speaker button** under an answer: reads that answer aloud.

**Speaking over Rafik**

- You can speak while Rafik is thinking or speaking. He pauses in the middle of his sentence (about half a second after your voice starts), listens, and then:
  - a real sentence: he stops and answers that instead;
  - "stop", "wait", "attends", "arrête": he is quiet and listens (the conversation stays open);
  - "ok", "yes", "oui", "d'accord", "hmm": he goes on from where he paused;
  - "goodbye", "au revoir": the conversation ends;
  - a noise without words, or his own voice coming back from the loudspeakers: he goes on.
- The decision is made after your words are written, so a false alarm costs a pause of 3 to 4 seconds.
- With loudspeakers the browser removes most of Rafik's own voice from the microphone, and his own words are recognised and ignored. If he still pauses by himself, lower the volume, use headphones, or untick "I can interrupt Rafik by speaking" in *Voice settings* (then tap the circle to interrupt).

**Automatic language (French / English)**

- The language is found **from your voice**, sentence by sentence, by a speech recogniser that runs **on this PC** (Whisper, model `base`). Nothing has to be selected, and the EN / FR switch of the website is not used (it only breaks a tie when the very first sentence is unclear).
- Rafik answers, and speaks, in the language he just heard. If you change language in the middle of a conversation he follows at once and keeps the thread of the conversation.
- A short or unclear word ("ok", "super", "stop", a name) never changes the language: a switch needs a real sentence (rules in `backend/app/voice/lang.py`).
- The screen shows the detected language under the circle.

**The voice itself**

- One neural voice for everything Rafik says: by default **Brian**, one of Microsoft's multilingual neural voices. The same voice speaks French and English, so Rafik stays the same person when the language changes. Other voices (Andrew, William, Emma, Ava) can be chosen in *Voice settings*, where six buttons let you **listen** to the voice in each tone.
- Tone: in a voice conversation Rafik picks a tone for each answer (warm, neutral, serious, calm, upbeat). It only changes rhythm and intonation slightly; there is no sound effect.
- Every sentence is brought to the same loudness, never above full scale (no clipping), with a short fade when you interrupt.
- Rafik starts speaking after his first sentence is ready; the next ones are prepared while he speaks.

**The microphone**

- Use the site in **Chrome or Edge** (`http://127.0.0.1:8000`) and click *Allow* when the browser asks for the microphone. An embedded browser without microphone access cannot be used for voice; the site says so when you try.
- Windows sometimes gives the browser an input that is not a microphone ("Mixage stéréo" / "Stereo Mix" records the sound of the PC, not your voice). Rafik notices it, takes a real microphone instead and says which one. You can also choose the microphone yourself in *Voice settings*.
- If a microphone gives no sound at all (muted, wrong one), a note says so after a few seconds.

**Speed**

- Your words are written about half a second after you stop speaking. The recogniser listens to each sentence once, and only to the sound that was spoken (before: twice, and 30 seconds each time). Writing starts during your pause, 0.3 s after your last word; if you go on, that early try is thrown away.
- A sentence ends after 0.7 s of silence in a conversation, 0.9 s in dictation.
- In a voice conversation Rafik reasons less before he speaks (`VOICE_EFFORT = "low"` in `backend/app/rafi9/agent.py`); the figures still come from the same tools. Typed questions keep the normal setting.
- He speaks in pieces that grow: a few words first, then a short piece, then normal sentences cut at commas. The voice service prepares one piece at a time (two at once are slower), each while the piece before is being said.

**Moving Rafik's window**

Rafik's window always floats over the page: the page keeps its full width when the window opens. Grab the purple header with the mouse and drag it anywhere on the screen. The place is remembered. To put it back on the right: the button in the header (a small panel icon), or a double-click on the header. On a narrow screen (under 720 px) the window stays on the right.

**A faster voice with Azure Speech (optional)**

The free voice service is irregular (a sentence can take 1 to 7 seconds). Microsoft's official service, Azure Speech, has the same voices (Brian, Andrew, William, Emma, Ava) and is built to answer fast. It needs a key that only you can create:

1. Go to `https://portal.azure.com` and sign in with a Microsoft account (creating an Azure account asks for a phone number and a bank card to check your identity).
2. *Create a resource* → search **Speech** → *Create*. Choose a region near you (for example *France Central*) and the pricing tier **Free F0** (a monthly allowance of characters at no cost; check the current amount on Azure's price page).
3. Open the resource → *Keys and Endpoint*. Copy **KEY 1** and the **Location/Region** (for example `francecentral`).
4. In the `.env` file, fill the two lines `AZURE_SPEECH_KEY=` and `AZURE_SPEECH_REGION=`. Never paste the key in a chat.
5. Restart the site. *System* is not needed: Rafik uses Azure as soon as the key is there.

If Azure refuses the key or does not answer, Rafik uses the free service for that sentence and a line in the server log says why. Tested on 22 December 2026 with a real key (student account, region `germanywestcentral`, free tier): the site sent Rafik's sentences through Azure and each one came back in about 0.9 to 1.7 seconds, in French and in English. A student account only accepts a few regions: *Policy → Assignments → Allowed resource deployment regions* lists them. The free tier limits the number of requests per minute; when the limit is reached Rafik uses the free service for one minute.

**Saved versions (rollback)**

- `python tools/snapshot.py list` shows the saved copies of the code, `python tools/snapshot.py restore <name>` puts one back (then restart the site). Your `.env` and your conversations are never touched.
- `v1-voice-fast` is the version of 22 December 2026, 20:57: fast voice, speaking over Rafik, automatic microphone, before the Azure option.
- `v2-azure-voice` is the same version plus the Azure Speech option (22 December 2026, 21:36).
- `v3-movable-window` adds the movable Rafik window (22 December 2026).
- `v4-floating-window`: the window always floats over the page, the page no longer shrinks (22 December 2026).
- `v5-payment-models`: adds the four customer-payment models on the Payments and Cash pages (22 December 2026). **This is the rollback point**: the version to return to if the speed work below is not wanted (`python tools/snapshot.py restore v5-payment-models`, then restart the site).
- `v6-speed`: the speed work of 23 December 2026 (see the "Speed" section).
- `v7-rafik-portrait`: Rafik's new face, the man in the blue suit (23 December 2026). Nothing else changed.
- `v8-bought-sold-115`: the upper limit of the tile "Bought vs sold" (Suppliers page) goes from 110% to 115% (23 December 2026). The limits of the tiles are settings in `backend/app/bi/core.py`. In Power BI the same setting, the measure `Bought vs Sold High %`, is still 110% until it is changed there: the figure is identical on both sides, only the colour of a month between 110% and 115% differs.
- `v9-simple-model-cards`: the model cards no longer show scores and technical notes (23 December 2026).

**Good to know (honest limits)**

- The neural voice comes from Microsoft's online service through the free `edge-tts` package: no key, but it needs internet, it is not an official paid access, and it is sometimes slow (measured here: 1.5 to 5 seconds per sentence, "Andrew" often failed). When it does not answer, the same answer continues with the PC's own voice and a note says so. For a faster and even more natural voice, a paid voice service with its own key (Azure Speech or ElevenLabs) would be needed; it is not installed.
- Privacy: your **voice never leaves the PC**. The **sentences Rafik says aloud** are sent to Microsoft's voice service to produce the sound (untick "Natural voice" in *Voice settings* to keep everything on the PC, with the PC's own voice). Spoken sentences are also kept as sound files in `backend/data/voice-cache` so that a repeated sentence is instant.
- Measured delay between the end of your question and Rafik's voice: it depends mostly on the language model (1 to 3 s) and on the voice service (0.7 to 2.5 s for the first words, sometimes more).
- A single very short word can be misheard by the recogniser (in tests a clipped "Okay" was missed; "Yes", "No", "Oui", "Non", "Stop", "Au revoir" were right). `VOICE_STT_MODEL=small` in `.env` is more exact but about 3 times slower.
- The first time, the recogniser model (about 150 MB) is downloaded once; this needs internet.
- If the recogniser of the PC is not available, the browser's own speech recognition is used instead (Chrome or Edge, online); in that case the language follows the EN / FR switch.
- Arabic and Tunisian Derja are not included: the recogniser and the voice are set up for French and English only.

Rafik's face is the round portrait `frontend/public/rafik/rafik.webp` (512 x 512, transparent background), shown by `frontend/src/ui/RafikMark.tsx`. It is one picture, used in every mood (waiting, listening, thinking, speaking); the rings and colours around it show what he is doing. To change it, replace that picture and run `npx vite build` in `frontend`; to give him one picture per mood, add them to the same folder and name them in `FACES` in `RafikMark.tsx`. (Until 23 December 2026 the face was the woman portrait of the FinAll hackathon, in four moods: it is still inside the saved versions up to `v6-speed`.)

A conversation saved before Rafik's instructions change keeps its words: its hidden reasoning blocks are dropped automatically, because Claude refuses reasoning made under other instructions.

## 3. What is inside

| Page | Power BI page | Models |
|---|---|---|
| Executive overview | Alerts & Follow-up | place reserved |
| Sales | Sales Performance | place reserved |
| Payments | Payment Follow-up | place reserved |
| Suppliers | Supplier Management | **Product category** (classification), **Days to payment** (regression), place reserved |
| Pricing | Product Price Management | place reserved |
| Cash & collections | Cash & Collections | place reserved |
| Customers | Customer Management | place reserved |
| Data & system | (new) | sync status, watched tables, models, security |

- Every KPI and visual of the report is listed in [docs/bi-inventory.md](docs/bi-inventory.md) with its Power BI reference.
- Click a bar, a slice or a table row to filter the whole page. Click a month to zoom on it. The ✨ button asks Rafik to explain a figure or a chart.
- English / French: the EN / FR switch at the bottom left.

### Look and feel (glass design)

- Every panel is frosted glass over a slow, coloured background. The moon / sun button at the top right switches between **light glass** and **dark glass**; the choice is remembered.
- Things rise out of a soft blur when a page opens, figures count up, charts draw themselves and glide to their new values when a filter or SQL Server changes them.
- If Windows is set to "reduce motion", the animations are switched off. On a slow graphics card the site notices it and stops the moving background by itself.
- The design lives in `frontend/src/app.css` (glass system), `frontend/src/ui/Aurora.tsx` (background) and `frontend/src/theme.ts` (light / dark). After a change, run `npx vite build` in `frontend`.

### Stock page (added 31 December 2026, not in the Power BI report)

An eighth page, `/stock`, built from the same stock movements (`DIM_STOCK`) and the same rules as the stock figures of the other pages:
the quantity available of a product is the balance of its latest stock movement (the rule of the low-stock alert of the overview),
units received and sold are the measures of the Suppliers page. It adds two definitions of its own: a product is *dormant* when it is in
stock with no movement for 90 days (`core.DORMANT_DAYS`), and *days of stock left* = units in stock / (units sold in the last 30 days / 30).
Its visuals carry the "Extra view" badge because they have no Power BI original. Stock levels are those of the last day with data and do not
follow the period filter. The page keeps a reserved place for the stock models (three files were received, without the notebook that says
what they predict, so they are not installed). `tests/test_stock_page.py` checks the page against the overview and Suppliers figures.

## 4. Live sync with SQL Server

SQL Server is the only source of data. Nothing is copied to files.

- Every 2 seconds the site asks SQL Server which tables changed (system views), confirms with a row count + checksum,
  reloads only the changed tables, and pushes the new figures to the open pages. No refresh needed.
- Every 20 seconds it checks the checksum of all 18 tables, as a safety net.
- The pill at the top right shows **Live / Reconnecting / Offline**. The *Data & system* page lists each change detected.
- Nothing was added to your databases for this (no trigger, no table, no column). ML models are never retrained automatically.

Proof you can run yourself (it flips one flag for 20 seconds and puts it back, then proves the table is identical):

    %USERPROFILE%\.venvs\pharma-platform\Scripts\python.exe tools\sync_test.py

## 5. Machine-learning models

**What a model card shows (since 23 December 2026).** The cards speak to the person who decides: the name of the model, one paragraph on what it does, and the button to try it on a real record. The scores (accuracy, F1, R², silhouette, number of training rows) and the technical limits are no longer shown on the cards, at the owner's request: the decision-maker did not understand them. Nothing was deleted from the models or from the server: the scores and the limits are still written in this section, and Rafik still gives them in plain words when asked "how reliable is this model?" (the star button on each card asks him exactly that).

The two notebooks did not save a model file, so `tools/build_models_from_notebooks.py` ran their cells **unchanged**
and saved the best model of each: Gradient Boosting (category) and Linear Regression (days to payment).
Nothing was corrected or re-tuned. Files are in `backend/models/`.

A prediction always uses the real model with exactly its training inputs, in the same order. Inputs are read from
SQL Server; if one does not exist there, the page (and Rafik) asks you for it and refuses to predict without it.

**To add one of the next models** (3 steps):

1. Put in `backend/models/` : `<key>.joblib` (the fitted model), `<key>.enc.joblib` (classes of each label-encoded column),
   `<key>.json` (features in training order, metrics, notebook name). Same format as `category.json`.
2. In `backend/app/ml/registry.py`, add an entry to `SPECS` (page, title, labels of the inputs) and lower `RESERVED` for that page.
3. In `backend/app/ml/features.py`, add the SQL that rebuilds the model's inputs for one record.

The model then appears in its page, in *Data & system*, and Rafik can run it.

### Product price management: the three models of Ines (Pricing page)

Delivered as `modeles_pharmacie_ines.zip`. The whole package is copied **unchanged** in `backend/models/ines/` and the website
calls her own functions in her own `predict.py` (`backend/app/ml/pricing.py` only finds the product and words the result).

| Model | What it gives | Inputs, read from SQL Server (`SA_DB_Pharma`) |
|---|---|---|
| Recommended selling price (Ridge) | advised price excl. VAT + raise / lower / keep | table `produit`: purchase cost, family, brand, VAT, current price. Elasticity is optional and typed by hand. |
| Profitability level (XGBoost) | Perte / Faible / Rentable + advised action | product number and label from the sale lines; catalogue price = list price of the last counter sale; cost = price of the last supplier invoice (else last stock cost). Both prices can be corrected before running. |
| Margin group (K-Means) | low / medium / high margin | table `produit`: purchase price, selling price |

Things to know:

- **Library versions.** Her models need scikit-learn 1.9.1 and XGBoost 3.5.0, now installed (`backend/requirements.txt`). The two
  older models were saved with scikit-learn 1.8: they are opened through a small address fix (`registry._open`), and a test
  recomputes their answers by hand from the numbers stored in the files to prove nothing moved.
- **The XGBoost file was saved on another operating system.** Windows refuses its training-time random state ("input stream
  corrupted"). `backend/app/ml/xgb_compat.py` then gives XGBoost the saved trees, byte for byte, without that random state
  (it plays no part in a prediction). A test evaluates the 450 saved trees by hand and compares with XGBoost: same result.
  Ines can avoid this by also saving with `model.save_model("x.ubj")`; it is not needed.
- **Open point, profitability model.** Its training file (`pricing_rentabilite_smote.xlsx`) is not in the zip, so how the
  "catalogue price" and "cost" columns were built could only be checked on her own example (product 7: 14.364 and 10.64, the
  same values SQL Server gives). With that Excel file the rule can be checked on every product.
- Limits written by Ines (77.7 % accuracy on real products, class "Faible" weak, groups driven by price level): told by Rafik; shown on the cards until 23 December 2026.
- The model's own warnings (`avertissements`) are always displayed under the result.
- The folder name `ines` is short on purpose: with a longer one the path of the biggest file passes the Windows 260-character limit.

### Customer payments: the four models of the zip `modeles_paiement` (Payments and Cash pages)

Delivered on 22 December 2026 as a zip with 4 notebooks (the labs) and, for each model, the complete pipeline saved by its notebook.
They are used **as delivered**: nothing was retrained, re-tuned or corrected. Each one has its card on the page it belongs to.

| Model (key) | Page | What it says | Lab score |
|---|---|---|---|
| Busy or quiet 2-hour slot (`busy_slot`), KNN | Payments | whether a slot between 8 h and 20 h will have more than 8 customer payments | 82.5 % right, finds 92 % of busy slots |
| Type of a customer payment (`payment_type`), K-Means | Payments | which of 4 groups a payment belongs to (small / large without method, cash, card-cheque-credit) | silhouette 0.681 |
| Collections of a day (`daily_collections`), Lasso | Cash | the total collected from customers in a day | R² 0.906, average error 354 |
| Collection level of a part of the day (`collection_level`), logistic regression | Cash | low / medium / high for the morning, midday or afternoon | 82.6 % right, AUC 0.948 |

How it works:

- The labs were run on `Payment.csv`. The table `dbo.payment` of the staging database holds the same rows, so the website rebuilds the labs' tables
  from SQL Server, live (`backend/app/ml/paymodels.py`), and gives one row to the saved pipeline. The tests rebuild every number printed in the labs
  (rows, medians, limits, scores, group sizes) from SQL Server and compare.
- The page shows next to each answer **what SQL Server really recorded** (number of payments of the slot, real total of the day), so you can judge the model.
- The slot model can be run for the day after the last payments: its inputs (the day before, the week before, the 4 weeks before) already exist.
- The two collection models need the number of payments of the period itself. For a coming day you type the values you expect; the page proposes the
  average of the last 4 same weekdays read in SQL Server, and you decide. Changing a value read from SQL Server is shown as a simulation.

Limits, told by Rafik (not corrected, as agreed; they were also shown on the cards until 23 December 2026):

- The two collection models do not forecast alone: they need the number of payments of the period they describe.
- In the labs, a payment above 183.036 counts as 183.036. So "collections" of a day with large payments is lower than the real cash (both figures are shown).
- Most past days were used to train the models: trying them on a past day is not an independent test. The honest scores are the labs' test scores above.
- 88 % of the payments have no recorded method: for them the payment group only says "small amount" or "large amount".
- The slot model never saw a Sunday and refuses one. A payment method the K-Means model never saw is refused, not guessed.
- The daily model was trained on 140 days only, with one exceptional day (29/11/2024).
- The labs write "€" on their charts; the data is in the pharmacy's own currency, so the website shows amounts without a currency sign, like the other pages.
- File names: the zip's folder names are too long for Windows inside a deep folder, so each `pipeline_complet.joblib` is stored under a short name
  (`backend/models/paiement/1_tranche.joblib` …). The files are byte-for-byte the delivered ones (a test compares them with `livraison.zip`, the zip itself, kept beside them).

### Customer late payment: the three models of the zip `Projet_ML_Parapharmacie` (Customers page, simulator)

Three cards, one per XGBoost model, take the same described invoice: "Will this invoice be paid late?" (late or on time), "How many days late will this invoice be paid?", and "Small or big delay for this invoice?" (on time, small delay of 1 to 15 days, or big delay). The model files in `backend/models/clients` are the delivered ones, unchanged; the whole delivery is kept beside them in `livraison.zip`.

**It is a simulator, not linked to SQL Server.** The models were trained on a separate file of 632 invoices (`parapharmacie_paiements_2_dd.csv`) with columns the data warehouses do not hold: due date, credit limit, order channel, the customer's history of delays. So nothing is read from the database and nothing is guessed: you describe the invoice (17 values, with lists to choose from, or "Start from the usual values", which are the values the models themselves use for an empty cell), and the models answer. The share of earlier invoices paid late is computed from the two counts you type, as in the training file.

Scores on the lab's test set of 127 invoices, computed again by `tests/test_customer_models.py`: days late R² 0.932 (average error 3.1 days); late or not, accuracy 0.874; delay level, accuracy 0.811. Small delays are the hardest to recognise. The percentage shown is a risk score, not an exact probability. A value outside what the models saw in training gives a warning. The Customers page keeps a free place for a future model trained on the platform's own data.

## Speed (work of 23 December 2026)

Measured in a real browser on a test copy, before and after. Nothing in the look was replaced; no figure, visual, model or Rafik feature was removed.

| What | Before | After |
|---|---|---|
| Server start, until it answers | about 8 s | about 2.6 s |
| First page after a start | 4 to 11 s (models and pages were prepared on the first click) | ready before you sign in |
| Changing page | 70 to 800 ms, with a grey placeholder each time | 10 to 60 ms, no placeholder |
| Screen freeze when a page opens | up to 215 ms | none above 55 ms |
| First paint of the site | 252 ms | 108 ms |
| File the browser must read before showing anything | 1,314 KB | 304 KB |

How:

- **The server prepares ahead** (`backend/app/warm.py`). At start, and again after every change in SQL Server, it calculates the pages and opens the
  model files in the background. These are the same calculations as before, only done earlier. The Claude library, which alone took most of the start
  time, is loaded in the background too.
- **The browser keeps a short memory of pages** (`frontend/src/data.ts`) and fetches the other pages while idle, and a page as soon as the pointer
  reaches its menu entry. SQL Server stays the only source of truth: every visit still asks the server again; when SQL Server changes, the pages concerned
  are forgotten at once; while the live link is down nothing kept is shown. These rules have their own tests (`npm test` in `frontend`).
- **Charts are created one per frame**, and only when they come near the visible part of the page (they used to be created all at once: the freeze).
- **The counting of the KPI tiles** writes its digits straight into the page (it used to redraw each tile at every frame, with a library for this alone).
- **Rafik** no longer re-reads every earlier answer at each new word; he, the charts and the system page are now separate files loaded side by side.
- **The 3D molecule** is drawn only while it is on screen and the tab is visible (it used to be redrawn for ever).
- **Moving between pages** uses a shorter version of the same glass arrival (no blur, so it runs on the graphics card alone). The first screen keeps the full one.
- Small things: every button answers the press at once; explanation bubbles near the window edge are no longer cut off; a new page starts at its top;
  searching a long table waits for a pause in the typing; if the site is updated while a tab is open, the tab loads the new version by itself.

Scrolling was already smooth before (about 140 images per second, no slow frame), so the glass effects themselves were left as they are.

## 6. Tests

    cd backend
    %USERPROFILE%\.venvs\pharma-platform\Scripts\python.exe -m pytest tests -q
    cd ..\frontend
    npm test

62 tests: sign-in and security, the 7 pages, filters, tables, speed work (pages prepared ahead give exactly the calculated figures), ML models (9 delivered), Rafik tools and agent loop, sync, voice (language rules, tone, a real spoken conversation that changes language).
They read SQL Server but never write to it, and use their own temporary folder for passwords and chats.
`npm test` runs 7 more tests on the browser's page memory (it must never show a figure the server did not just confirm when the live link is down, and must forget a page the moment SQL Server changes).

`tools/verify_bi.py` compares every KPI with Power BI itself (open `BI_Pharma.pbip` in Power BI Desktop first):
158 values under 7 filter combinations.

## 7. What is added on the PC

- SQL Server: one database user **`pharma_web_reader`** (no login, read-only, writes denied) in the three databases.
  The website and Rafik read through it, so they cannot change the data. `setup_database.bat` creates it on a new PC;
  on existing databases run `database/sql/90_readonly_user.sql` once.
  To remove it: `DROP USER pharma_web_reader` in each database. No table, column or row was changed.
- Python environment: `%USERPROFILE%\.venvs\pharma-platform`.
- The Power BI project, the notebooks and their CSV files were only read.

## 8. Good to know

- **Days-to-payment model**: the notebook trained it with the *date of the first payment* as an input. For an unpaid invoice
  that date does not exist, so you must type the planned date, and the result mostly follows it. The page says so.
- Both models label-encode names and dates. A value never seen in training is encoded by its position between known values
  and a warning is shown. Set `ML_STRICT_ENCODING=true` in `.env` to refuse such predictions instead.
- *Supplier postal code* and *supplier balance* are not in SQL Server (only in the training CSV): the model asks for them
  and proposes the training-file value.
- Product categories of purchases come from your labelled file `produits_par_fournisseur.csv`; new purchase lines are
  classified by the category model.
- The warehouse has no purchase cost per product sold and no supplier debt amount: margin and supplier balances cannot be shown.
- The stock-expiry measures of the Power BI model use an Excel file that is not in SQL Server and have no visual in the report: not on the site.
- The rebuilt models score slightly differently from the notebook printouts because the notebooks' train/test split is random
  (accuracy 0.954, R² 0.982 on this run).
