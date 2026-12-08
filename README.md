# 🎬 Kino & Anime VIP Telegram Bot

O'zbekcha ko'p funksiyali Kino, Anime va 18+ VIP Telegram bot.

## Asosiy imkoniyatlar
- **Majburiy obuna (`📢`)**: Admin kanallarni qo'shishi/o'chirishi va yoqib-o'chirishi mumkin. **VIP foydalanuvchilar majburiy obunasiz foydalanadi!**
- **Alohida bo'limlar**: `🎬 Kinolar` va `🍥 Animelar` alohida menyu va katalogda.
- **Kod orqali qo'shish va qidirish**: Admin kontentga istalgan kod (masalan `101`, `A12`) beradi; foydalanuvchi kod yoki nom yuborib topadi.
- **Ko'p qismli player**: Katalog/menyu ichidan ko'rish va video ostidagi tugmalar (`⬅️ Oldingi qism`, `1 | 2 | 3`, `Keyingi qism ➡️`) orqali qismlarni almashtirib tomosha qilish.
- **🔞 18+ VIP Bo'limi**: `🔞 18+ Kinolar` va `🔞 18+ Animelar` alohida qismda — faqat faol VIP obuna egalariga ochiladi (18+ forward himoyasi ham bor).
- **👑 VIP Tariflar (1 hafta / 1 oy / 3 oy)**:
  - Admin har bir tarif narxini va to'lov karta raqamini o'zgartira oladi.
  - Foydalanuvchi menyudan VIP tarif tanlab to'lov chekini yuboradi, admin 1 tugma bilan tasdiqlaydi.
- **🎁 VIP Sovg'a qilish**: Bot egasi istalgan foydalanuvchiga ID, `@username` yoki forward orqali 1 hafta / 1 oy / 3 oy / istalgan kun VIP sovg'a qila oladi.
- **Qo'shimcha imkoniyatlar**:
  - ❤️ Sevimlilar ro'yxati
  - 👍/👎 Reyting va 👁 Ko'rishlar soni
  - 🔥 Top & Yangi kontentlar
  - 🎟 VIP Promokodlar tizimi
  - 📣 Barchaga / VIP / Oddiy foydalanuvchilarga xabar tarqatish (Broadcast)
  - 📊 To'liq statistika va qo'shimcha adminlar tayinlash

## Ishga tushirish
```bash
pip install -r requirements.txt
python bot.py
```

### 24/7 Cloud Hosting (Railway / Render / VPS)
`Dockerfile` va `Procfile` tayyor. `.env` dagi `BOT_TOKEN` va `OWNER_ID` ni server Environment Variables ga kiriting.
