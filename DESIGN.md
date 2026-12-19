# Dizayn üçün izah

Bütün interfeys bir fayldadır: [`static/index.html`](static/index.html) (HTML, CSS və JavaScript birlikdə). Onu dəyişmək və ya tam əvəz etmək olar. Python fayllarına toxunmaq lazım deyil.

## Səhifəni açmaq

`START.bat` (Windows) və ya README-dəki "Başlamaq" bölməsi. API açarı lazım deyil: açarsız ehtiyat rejim işləyir və pul xərclənmir. `index.html` faylını dəyişəndən sonra brauzeri yeniləmək kifayətdir.

Yeni dizayn şəkil, CSS və ya JS faylını ayrıca istəyirsə, bilin: server yalnız `index.html` faylını verir. Ya hər şeyi bu faylın içinə yığın, ya da `main.py`-da statik qovluğu açmaq lazımdır.

## Serverlə danışmaq

| Sorğu | Göndərilən JSON | Nə vaxt |
|---|---|---|
| `POST /ui/turn` | `{"message": "...", "fixture": "split"}` | Söhbətin ilk mesajı |
| `POST /ui/turn` | `{"message": "...", "session_id": "..."}` | Sonrakı mesajlar |
| `GET /ui/preview?fixture=split` | yoxdur | Açılışda balansı göstərmək. Yalnız oxuyur, söhbət yaratmır |
| `POST /ui/repeat` | `{"session_id": "..."}` | Son sorğunu eynilə təkrarlamaq. İkinci ödəniş yaranmır |

`fixture` sınaq hesabıdır: `split`, `standard`, `exact`, `wallet`, `low`, `blocked`, `used94`, `used95`, `weekly`, `offline`, `reject_once`, `lost_once`.

Səhifə `/chat` ünvanını birbaşa çağırmamalıdır, o, təşkilatçı üçündür.

### Cavab

```json
{
  "session_id": "s_...",
  "reply": "3 GB əlavə internet 28 gün üçün 9,00 AZN-dir. Avtomatik yenilənir. Tarifiniz dəyişmir. İstifadə 95% olduğu üçün 95% şərti ödənir. Əvvəlki paket müddəti bitənədək qalır, yalnız sonuncu paket yenilənəcək. Bu alış üçün mobil balansdan 9,00 AZN, pulqabından 0,00 AZN tutulacaq. Təsdiq edirsiniz?",
  "source_ids": [
    "NET-01",
    "GEN-01",
    "NET-24",
    "NET-25",
    "HP-05",
    "HP-06"
  ],
  "offer": {
    "gb": 3,
    "days": 28,
    "price_q": 900,
    "mobile_q": 900,
    "wallet_q": 0
  },
  "card": null,
  "trace": {
    "engine": "offline",
    "action": "local",
    "reason": "offline",
    "ms": 23
  },
  "repeated": false,
  "account": {
    "tariff": "DigiMax 5 GB",
    "line": "active",
    "roaming": true,
    "mobile_q": 1200,
    "wallet_q": 100,
    "purchases": 0,
    "receipt": null,
    "packs": [
      {
        "auto_renew": true,
        "pack_id": "NET-02",
        "used_pct": 95,
        "gb": 6,
        "days": 28
      }
    ]
  },
  "sources": [
    {
      "id": "NET-01",
      "title": "3 GB əlavə internet",
      "text": "3 GB internet paketi 9 AZN-dir və 28 gün qüvv…"
    }
  ]
}
```

| Sahə | Nə göstərmək |
|---|---|
| `reply` | Köməkçinin mətni. Həmişə göstərilir |
| `offer` | Təsdiq gözləyən təklif və ya `null`. Ödəniş bölgüsü: `mobile_q` və `wallet_q` |
| `account` | Balans, tarif, xətt, paketlər, alış sayı (`null` ola bilər). Hər cavabdan sonra yeniləyin |
| `sources` | Mənbələrin kodu, adı və mətni |
| `card` | "Pulum hara gedir?" kartı və ya `null` |
| `trace` | Texniki görünüş: qərar və vaxt |
| `repeated` | `true` olanda saxlanmış cavabdır |

`_q` ilə bitən bütün məbləğlər **qəpiklədir**: `900` = 9,00 AZN.

### "Pulum hara gedir?" kartı (`card`)

```json
{
  "amount_q": 35,
  "period": "daily",
  "month_q": 1050,
  "year_q": 12775,
  "together": false,
  "more": 0,
  "certain_name": false,
  "options": [
    [
      {
        "name": "İnanırsan İnanmırsan",
        "price_q": 35,
        "stop": "6000-ə “stop oyun”",
        "to": "6000",
        "copy": "stop oyun"
      }
    ],
    [
      {
        "name": "Balans Oyunu",
        "price_q": 35,
        "stop": "4000-ə “stop mentiq”",
        "to": "4000",
        "copy": "stop mentiq"
      }
    ]
  ],
  "all": {
    "provider": "BG Mobile",
    "stop": "4027-yə pulsuz “STOP”",
    "to": "4027",
    "copy": "STOP"
  }
}
```

`copy` müştərinin kopyalayacağı SMS mətni və ya koddur, `to` isə SMS-in göndəriləcəyi nömrədir.

### Xətalar

`429`: çox sürətli yazılır. `503`: gündəlik limit dolub. Digər: serverə qoşulmaq mümkün olmayıb.

## Saxlanmalı olanlar

- Təsdiq və imtina düymələri mətn göndərir: `Təsdiq edirəm`, `İmtina edirəm`. Ödəniş yalnız istifadəçinin öz kliki və ya mesajı ilə olmalıdır.
- Qiymət, müddət, avtomatik yenilənmə və ödəniş bölgüsü təsdiqdən əvvəl görünməlidir.
- Mənbələri açmaq mümkün olmalıdır.
- Server mətnlərini `textContent` ilə yazın, `innerHTML` ilə yox.
- Giriş kodu və API açarı səhifəyə heç vaxt gəlmir, belə də qalmalıdır.
- Telefonda (375 px) işləməlidir.
- Cavab təxminən 2,5–4 saniyə çəkir, gözləmə işarəsi lazımdır.

## Yaxşılaşdırmaq üçün tapdıqlarımız

1. Alışdan sonra aydın nəticə yoxdur: balansın əvvəl və sonra necə dəyişdiyi görünmür (telefonda balans menyudadır).
2. Təsdiq və ya imtinadan sonra köhnə təklifin bağlandığı yazılmır, düymələr sadəcə solur.
3. Mənbələr bağlı halda yalnız kod kimi görünür, adları yoxdur.

Münsiflər müştəri təcrübəsinə 15 bal verir: tapşırığın rahat tamamlanması, ödəniş bölgüsünün aydınlığı, mənbələrin görünməsi və təbii Azərbaycan dili.
