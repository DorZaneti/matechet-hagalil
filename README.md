# מתכת הגליל: מטלת בית

| חלק | תיקייה | איפה רץ |
| --- | --- | --- |
| א' ניתוח מקרה ואפיון | מסמך נפרד (Claude Docs) | — |
| ב' מערכת monday + סקריפט ייבוא | `part-b-monday/` | workspace "מתכת הגליל" ב-monday |
| ג' פורטל לקוח | `portal/` | Vercel (Root Directory = `portal`) |
| ד' סוכן קליטת הזמנות + "איפה ההזמנה שלי?" | `agent/` | Render (`render.yaml`) |

## קישורים

| מה | איפה |
| --- | --- |
| פורטל לקוח | https://matechet-agent.vercel.app (כניסה בקישור אישי לכל לקוח. קישורי הדמו נשלחים בנפרד ולא נשמרים בריפו) |
| סוכן | https://matechet-agent-55h7.onrender.com/health (שרת חינמי: הבקשה הראשונה אחרי שינה לוקחת עד דקה) |
| monday | workspace "מתכת הגליל" (הזמנה נשלחת בנפרד) |
| אפיון (חלק א') | PDF מצורף להגשה |

## איך זה בנוי

```
דפדפן הקבלן ──► פורטל (Vercel, Next.js) ──► monday (מקור האמת)
                      │                          ▲     │ webhook ← מנקה את המטמון של הפורטל
                      ▼                          │
               סוכן (Render, FastAPI) ──► Claude │
                      └──────────────────────────┘ כותב הזמנה
GitHub Actions ──► /jobs/schedule כל בוקר עבודה (לוח זמנים + טיוטות תקועות)
```

- **הטוקנים רק בשרתים.** טוקן monday ומפתח Claude נמצאים במשתני סביבה ב-Vercel וב-Render. הדפדפן לא רואה אף אחד מהם.
- **המודל מחלץ, הקוד מחליט.** Claude ממלא טופס עם סכמה קבועה, ו-`validate.py` קובע "פתוחה" או "לבדיקה" לפי כללים קבועים.
- **אין סודות בריפו.** `.env` ב-`.gitignore`, יש רק `.env.example` עם שמות המשתנים. כל push נסרק ב-gitleaks (`.github/workflows/secrets.yml`), כולל כל ההיסטוריה. הסריקה הראשונה, עם detect-secrets, לא מצאה כלום.
- **מה שלא נשלף לא יכול לדלוף.** הפורטל מבקש מ-monday רשימה סגורה של עמודות, בלי מחיר והערות פנימיות.

## תוצאות

- **הסוכן:** 4/4 דוגמאות נכונות מול Claude Sonnet 5.5, בממוצע $0.014 להזמנה (בערך $4–5 ל-300 הזמנות בחודש). פירוט: `agent/README.md` ו-`agent/eval/eval_results.md`.
- **טסטים:** 34 בסוכן (`agent/tests`) ו-7 בפורטל (`portal/lib/mapping.test.ts`), כולם בלי מפתח API.
- **ייבוא:** האקסל נוקה ויובא, ודוח של כל תיקון ושל מה שלא יובא נמצא ב-`part-b-monday/out/import_report.md`.

## סדר הפריסה

1. **Render:** New → Blueprint → הריפו הזה. מזינים `ANTHROPIC_API_KEY` ו-`MONDAY_TOKEN`. בסוף מעתיקים את `AGENT_SHARED_SECRET` שנוצר ואת כתובת השירות.
2. **Vercel:** Import → הריפו הזה, עם Root Directory = `portal`. משתני סביבה: `MONDAY_TOKEN`, `MONDAY_WEBHOOK_SECRET`, `AGENT_URL` (הכתובת מ-Render), ו-`AGENT_SHARED_SECRET` (אותו ערך כמו ב-Render).
3. **webhook ב-monday:** הפקודה ב-`portal/README.md`.
4. **בדיקת לוח זמנים יומית:** ב-GitHub → Settings → Secrets and variables → Actions: secret בשם `JOBS_SECRET` (אותו ערך כמו ב-Render) ו-variable בשם `AGENT_URL`. הריצה: `.github/workflows/schedule.yml`, אפשר גם ידנית (Run workflow).
5. **קישורי לקוח:** `node portal/scripts/portal-link.mjs <client item id>`.

כל חלק כולל README משלו עם ההחלטות, הבדיקות והמגבלות.
