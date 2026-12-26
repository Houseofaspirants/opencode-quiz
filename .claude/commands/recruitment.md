---
description: Collect new recruitment notices from the Telegram bot and publish them as recruitment pages (asks before anything goes live)
---

Turn the recruitment notices I sent to my Telegram bot into pages on the site.

## Steps

1. Run `python3 scripts/recruitment_inbox.py` to pull new messages and PDFs, then `python3 scripts/recruitment_inbox.py --list`. If nothing is waiting, say so and stop. If it fails on the token or chat id, point me to the setup at the top of `scripts/recruitment_inbox.py`.
2. Read `content/recruitment/README.md` in full and follow every rule in it, plus the content quality rules in `CLAUDE.md`. Look at one existing pair (for example `pstcl-apprentice-2026-27.md` and `.pa.md`) for the exact shape.
3. For each waiting item:
   - **First check: can Punjab candidates apply?** (the owner's rule) Publish only recruitments that people from Punjab can fill the form for. Read the domicile and residence conditions in the official notice before writing anything. If the notice limits it to another state's or UT's domiciles, do not write a page: tell me clearly, "ਪੰਜਾਬ ਦੇ ਬੱਚੇ ਇਸਨੂੰ ਫਿੱਲ ਨਹੀਂ ਕਰ ਸਕਦੇ", with the recruitment's name and the line of the notice that says so, send the same message with `--reply`, and `--skip` the item. Central and other-state recruitments that are open to Punjab residents are fine. If the notice is not clear about it, ask me before writing the page.
   - Get the official notification: the PDF I sent, or the PDF/page behind my link. Use only the recruiting body's own website (`.gov.in`, `.nic.in`, or a host in `OFFICIAL_HOSTS`). If I sent a news or job-portal link, find the official notice from it and use only that. If you cannot find the official notice, do not guess: skip the item and tell me.
   - Check `content/recruitment/` and `grep -ril` for the same recruitment first. If it exists, update that page instead of making a second one.
   - Write `content/recruitment/<slug>.md` and `<slug>.pa.md`. Every number comes from the notice. A fact the notice does not state is left out. Write in our own words, never copy the notice. The Punjabi file inherits the facts and carries only its own text.
   - Save the official PDF as `assets/pdfs/recruitment/<slug>-notification.pdf` and set `pdf:` to it. Set `level:` to `central`, `punjab` or `other-state`.
   - If the notice gives a syllabus or exam pattern, add it as `syllabus:` rows (README, "Syllabus and exam pattern"), in both languages.
   - **An update to a recruitment we already have** (admit card, answer key, result, exam date, extended last date, corrigendum, merit list, interview): do not make a new page. Add one `updates:` row to that recruitment's English file (README, "Adding a board update"), save the board's PDF as `assets/pdfs/recruitment/<slug>-<type>.pdf`, and change the matching `dates:` row if a date moved. If no page exists for that recruitment yet, tell me and skip it.
4. Build and check: `python3 scripts/build_content.py` and `bash scripts/ci.sh`. Fix every failure; never hand-edit generated files and never remove a published URL.
5. **Stop and show me** for each recruitment (for an update: which page, the update type, its date, the official link and what changed): name, vacancies, qualification, age limits, fee, important dates (open, last date, exam), the official link used, and anything in the notice that was unclear or that you could not confirm. Wait for my "yes" or my corrections. Do not commit or push before that.
6. After I say yes: commit with the message `Add recruitment: <name>` and push to `main` (Cloudflare deploys it and the Telegram channel announcement runs by itself). Then run `python3 scripts/recruitment_inbox.py --done <ids>` for published items (`--skip <ids>` for skipped ones) and `python3 scripts/recruitment_inbox.py --reply "<name> is live: <page url>"`.

Report in Punjabi, short and plain.
