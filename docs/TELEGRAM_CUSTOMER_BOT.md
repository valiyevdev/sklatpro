# Neon Functions Telegram mijozlar boti

BotFather’dan olingan bitta bot tokeni Neon Function’da saqlanadi. Neon Function Telegram webhook’larini qabul qiladi, mijozlarni mavjud SKLAT Pro `sales.Customer` jadvaliga yozadi va Neon’dagi PostgreSQL bazasidan qarz holatini o‘qiydi. Har bir mijoz do‘konga tegishli taklif havolasi orqali to‘g‘ri kompaniyaga yo‘naltiriladi.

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

Har bir do‘kon uchun taklif havolasini yarating. `<COMPANY_UUID>` — SKLAT Pro’dagi kompaniya ID’si, `<BOT_USERNAME>` — BotFather bot username’i (`@` belgisiz):

```powershell
npm run db:manage -- create_telegram_company_invite <COMPANY_UUID> --bot-username <BOT_USERNAME>
```

Taklif kodi bazada faqat SHA-256 hash ko‘rinishida saqlanadi. Buyruq chiqargan havolani tegishli do‘kon mijozlariga yuboring. Buyruqni qayta ishlatish avvalgi faol havolani bekor qilib, yangisini yaratadi.

Shu taklif havolasini Operations → Customers sahifasidagi **Telegram bot havolasi** tugmasi ham yaratib ochadi. Har bosilganda yangi havola yaratiladi va oldingi faol havola bekor bo‘ladi.

## Function va webhook’ni joylashtirish

Function konfiguratsiyasi `neon-functions/neon.ts` ichida. `npm run deploy` Function’ni Neon’ga joylashtiradi; Neon CLI Function URL’ini chiqaradi:

```powershell
npm run deploy
```

Chiqqan URL oxiriga `/api/webhook` qo‘shib `.env.local` faylidagi `TELEGRAM_WEBHOOK_URL` qiymatiga yozing. So‘ng webhook va BotFather command menyusini ro‘yxatdan o‘tkazing:

```powershell
npm run set:webhook
```

Bot menyusida `/start`, `/status` va `/cancel` buyruqlari ko‘rinadi. Telegram webhook siri request header orqali tekshiriladi. Token command line argumentida yoki logda chiqarilmaydi.

## Bot vazifalari

- `/start <taklif-kodi>` — do‘kon taklif havolasidan boshlanadi; bot ism-familiya va mijozning o‘z telefon kontaktini so‘raydi.
- Telefon faqat taklif havolasidagi kompaniya doirasida qidiriladi. Bitta mos mijoz topilsa mavjud yozuvga ulanadi; topilmasa yangi `sales.Customer` yaratiladi. Bir nechta moslik bo‘lsa avtomatik bog‘lanmaydi.
- Ro‘yxatdan o‘tgach, qarz bo‘lsa POS va moliya qarzi alohida summa bilan ko‘rsatiladi.
- `/status` — foydalanuvchining ro‘yxatdan o‘tgan do‘konlari bo‘yicha qarzlarni alohida ko‘rsatadi.
- Eslatmalar muddatiga bir kun qolganda, to‘lov kuni va muddati o‘tgach har 7 kunda yuboriladi. Function Trigger `03:00 UTC` (Toshkent vaqti bilan `08:00`) ga qo‘yilgan, lekin dastlab o‘chirilgan bo‘ladi.
- `/cancel` — davom etayotgan ro‘yxatdan o‘tishni bekor qiladi.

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
