# Neon Functions Telegram mijozlar boti

BotFather’dan olingan bitta bot tokeni Neon Function’da saqlanadi. Neon Function Telegram webhook’larini qabul qiladi, mijozni saytning mavjud `sales.Customer` bazasidagi telefon raqami bilan aynan solishtiradi va Neon’dagi PostgreSQL bazasidan xarid hamda qarz holatini o‘qiydi. Botda alohida ro‘yxatdan o‘tish yoki ism-familiya to‘plash qilinmaydi.

## Kalitlar va xavfsizlik

- `TELEGRAM_BOT_TOKEN` — BotFather bergan bot tokeni. Faqat lokal `neon-functions/.env.local` fayliga kiriting; chatga yubormang va repoga qo‘shmang.
- `TELEGRAM_WEBHOOK_SECRET` va `TELEGRAM_CRON_PATH_SECRET` — `npm run init:env` tasodifiy yaratadi.
- `TELEGRAM_BOT_USERNAME` — Django saytida `sklatprobot` qiymati bilan oldindan sozlangan; boshqa username kerak bo‘lsa hosting muhitida override qilish mumkin. Bu ommaviy username, Neon Function siri emas.
- Neon `DATABASE_URL`’ni deployed Function’ga avtomatik beradi; `neon link` esa lokal `.env.local` fayliga ulanish ma’lumotlarini oladi.
- `SERVICE_ROLE_KEY` Neon uchun kerak emas. Supabase service-role kalitini yaratmang yoki kiritmang.
- Haqiqiy tokenni kiritishdan oldin Neon loyihasi va branch to‘g‘riligini tekshiring. Function deploy’i, migration va webhook o‘rnatilishi production muhitini o‘zgartiradi.

## Django saytini Neon bazasiga ulash

Vercel → Project → **Settings → Environment Variables** bo‘limida Production muhitida quyidagilarni sozlang:

- `DATABASE_URL` — Neon `sklatpro` loyihasidagi aynan `production` branch va `neondb` bazasining PostgreSQL connection string’i.
- `TELEGRAM_BOT_USERNAME` — botning ommaviy username’i. Koddagi `sklatprobot` default qiymati yetarli; faqat username o‘zgarsa hosting muhitida yangilang.

So‘ng Vercel’da Production deployment’ni qayta deploy qiling. [vercel.json](../vercel.json) build vaqtida `DATABASE_URL` mavjud bo‘lsa `python manage.py migrate --noinput` bajaradi. Shu sababli deploydan oldin connection string aynan kerakli branch’ga qarashini tekshiring. Neon Data API kerak emas: Django va Neon Function `DATABASE_URL` yordamida PostgreSQL’ga bevosita ulanadi.

Vercel va Neon Function’dagi `DATABASE_URL` aynan bir Neon project/branch/database’ga qarashi kerak. Aks holda sayt yaratgan taklif hash’i va Telegram Function tekshirayotgan ma’lumotlar boshqa-boshqa bazalarda qoladi va `/start` havolani tanimaydi.

## Neon CLI orqali tayyorlash

Neon Functions Node.js 24’da ishlaydi va faqat qo‘llab-quvvatlanadigan AWS regionlarida mavjud. Mavjud `winter-hat-32642093` loyihasining regioni Neon Console’da Functions uchun mosligini tekshiring.

PowerShell’da:

```powershell
npm install -g neon@latest
neon login
Set-Location .\neon-functions
npm install
npm run init:env
neon link --project-id winter-hat-32642093 --branch production
```

`neon link` yakunlangach, `neon-functions/.env.local` faylini tahrir qiling va `TELEGRAM_BOT_TOKEN` qiymatiga BotFather tokenini kiriting. `TELEGRAM_WEBHOOK_SECRET` va `TELEGRAM_CRON_PATH_SECRET` qiymatlarini o‘zgartirmang. Bu fayl `.gitignore`’da.

Database migrationlarini faqat kerakli Neon branch tekshirilgandan keyin qo‘llang:

```powershell
npm run db:manage -- migrate --noinput
```

Do‘kon taklif havolalari hozircha talab qilinmaydi. Mijoz /start bosib telefon raqamini ulaydi yoki raqamni matn sifatida yuboradi. Raqam barcha aktiv do‘konlarning `sales.Customer.phone` maydonida regexsiz raqamlar bo‘yicha qidiriladi.

## Function va webhook’ni joylashtirish

Function konfiguratsiyasi `neon-functions/neon.ts` ichida. `npm run deploy` Function’ni Neon’ga joylashtiradi; Neon CLI Function URL’ini chiqaradi:

```powershell
npm run deploy
```

Chiqqan URL oxiriga `/api/webhook` qo‘shib `.env.local` faylidagi `TELEGRAM_WEBHOOK_URL` qiymatiga yozing. So‘ng webhook va BotFather command menyusini ro‘yxatdan o‘tkazing. Webhook `message` va `callback_query` update’larini qabul qiladi; ikkinchisi inline tugmalar uchun kerak:

```powershell
npm run set:webhook
```

Bot menyusida faqat `/status` — **Mening ma’lumotlarim** buyrug‘i ko‘rinadi. `/start` bot bilan suhbatni boshlash uchun ishlaydi, lekin menyuda alohida buyruq sifatida ko‘rsatilmaydi. Telegram webhook siri request header orqali tekshiriladi. Token command line argumentida yoki logda chiqarilmaydi.

## Bot vazifalari

- `/start` — bot mijozdan telefon raqamini ulashishni yoki raqamni matn sifatida yuborishni so‘raydi.
- Telefon faqat mavjud saytdagi mijoz bazasi bilan solishtiriladi. Yangi mijoz yaratilmaydi; bir vaqtning o‘zida bir nechta moslik bo‘lsa xavfsizlik uchun bog‘lanish amalga oshirilmaydi.
- Mos mijoz topilgach, bot mijozning ismi, oxirgi xaridlari, POS va moliya qarzlarini alohida ko‘rsatadi.
- `/status` — ulangan mijozning do‘kondagi joriy holatini qayta ko‘rsatadi.
- Eslatmalar muddatiga bir kun qolganda, to‘lov kuni va muddati o‘tgach har 7 kunda yuboriladi. Function Trigger `03:00 UTC` (Toshkent vaqti bilan `08:00`) ga qo‘yilgan, lekin dastlab o‘chirilgan bo‘ladi.
- `/cancel` — davom etayotgan ro‘yxatdan o‘tishni bekor qiladi.

## Admin guruhini ulash

Botni guruhga admin qilishning o‘zi guruhni do‘konga bog‘lamaydi. Faol kompaniya UUID’si va bot username’i bilan bir martalik taklif yarating:

```powershell
python manage.py create_telegram_admin_invite <COMPANY_UUID> --bot-username sklatprobot
```

Buyruq chiqargan `/adminlink <TOKEN>` matnini bot admin bo‘lgan maqsadli guruhga yuboring. Taklifni faqat guruh admini ulashi mumkin va u 15 daqiqada tugaydi. Bot tasdiq xabarini yuborgach, yangi ulanish so‘rovlari o‘sha guruhga boradi. Mijoz o‘z so‘rovini tasdiqlay olmaydi.

## Davriy eslatmalarni yoqish

Eslatma Trigger deploy bilan o‘chirilgan holatda yaratiladi. Bot va migrationlarni qo‘lda tekshirib, ishga tushirishga tayyor bo‘lgandan keyin:

```powershell
neon triggers list --project-id winter-hat-32642093 --branch production
neon triggers enable <TRIGGER_ID> --project-id winter-hat-32642093 --branch production
```

Vercel’dagi eski Telegram reminder cron konfiguratsiyasi olib tashlangan. Ikkita scheduler bir vaqtda ishlamasligi uchun eski cron Vercel’da ham o‘chirilganini tekshiring.

## Loglarni ko‘rish

- Neon Console → **Functions** → `telegrambot` → **Logs**: webhook, API xatolari va reminder ishining umumiy loglari.
- Mijoz yoki kompaniya bo‘yicha metadata event log’ni Neon SQL Editor’da ko‘ring. `<COMPANY_UUID>` o‘rniga kompaniya ID’sini qo‘ying:

```sql
SELECT created_at, event_type, outcome, metadata
FROM telegram_bot_telegramboteventlog
WHERE company_id = '<COMPANY_UUID>'
ORDER BY created_at DESC
LIMIT 100;
```

Event log’ga mijoz ismi, telefon raqami, Telegram xabari, taklif kodi yoki bot token yozilmaydi. Qarz summasi ham metadata log’lariga kiritilmaydi.

## Manbalar

- [Neon Functions Telegram bot qo‘llanmasi](https://neon.com/docs/compute/functions/telegram-bot)
- [Neon Functions environment variables](https://neon.com/docs/compute/functions/environment-variables)
- [Neon CLI triggers](https://neon.com/docs/cli/triggers)
