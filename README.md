# Hackcell v0.7

Fakturasız xətt abunəçiləri üçün Azərbaycan dilində köməkçi. Çat səhifəsi və `POST /chat` eyni köməkçini işlədir.

**Model danışır, kod qərar verir, hesab xidməti təsdiqləyir.**

## Başlamaq

Python 3.10+ lazımdır. Windows-da `START.bat` faylını açın. Əl ilə:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-embed.txt
.\.venv\Scripts\python.exe get_embedder.py
.\.venv\Scripts\python.exe demo.py
```

Brauzerdə çat açılır. 8080 və ya 8765 portu tutulubsa, boş port seçilir.

## Modeli qoşmaq

`.env.example` faylını `.env` adı ilə kopyalayın və `ANTHROPIC_API_KEY` yazın. Açarı çata, koda və ZIP-ə yazmayın.

| Dəyişən | Mənası |
|---|---|
| `AYLA_MODEL` | `claude-sonnet-5-5` (ilkin) |
| `AYLA_EFFORT` | `low`, `medium` (ilkin), `high`. Dəqiqlik bərabərliyi həll etdiyi üçün ilkin seçim `low` deyil |
| `AYLA_THINKING` | `adaptive` (ilkin) |
| `HP_URL` | Təşkilatçının hesab xidməti. `/chat` yalnız bunu işlədir. Bağlantı açıq saxlanır (`link.py`), ödəniş sorğusu heç vaxt öz-özünə təkrarlanmır |

Açar yoxdursa və ya model cavab vermirsə, qayda əsaslı ehtiyat rejim (`manager.py`, `dialogue.py`) işləyir. O, yazı səhvlərini zəif anlayır, amma ödəniş qaydaları eynidir.

## Yoxlama

```powershell
.\.venv\Scripts\python.exe demo.py --test
.\.venv\Scripts\python.exe eval_live.py
```

Birinci əmr pulsuzdur və modelsiz işləyir: 10 açıq ssenari, ödəniş və qərar testləri. İkinci əmr real modeli öz yazdığımız ssenarilərlə yoxlayır: yazı səhvləri, rus dili, razılıq sərhədləri. Dəyişməyən sorğular `.eval_cache.json` faylından pulsuz təkrarlanır, yenilər kredit xərcləyir və xərc `--max` dollarına çatanda dayanır (ilkin 0,25). `--only` bir ssenarini seçir, `--fresh` hamısını yenidən soruşur, `--model claude-haiku-5-5` başqa modeli müqayisə edir.

## Bir mesajın yolu

1. `main.py` sorğunu qəbul edir. Eyni `request_id` və eyni giriş kodu gəlibsə, saxlanmış cavabı qaytarır. Söhbət kilidlənir, `GET /account` oxunur.
2. `brain.py` üç paketin hər biri üçün uyğunluğu və ödəniş bölgüsünü **modeldən əvvəl** hesablayır.
3. `retrieval.py` bilik bazasından mesaja uyğun 12 bölməni seçir (aşağıda: RAG). `model.py` bir çağırışda mesajı, söhbəti, bu hesablamaları və seçilmiş bölmələri göndərir. Model istəyi, razılığı, şərtləri, cavabı və mənbələri strukturlaşdırılmış JSON-da qaytarır.
4. `brain.py` nəticəni yoxlayır: mənbə kodu modelə göstərilən bölmələrdən olmalı, məbləğlər və USSD kodları bazada və ya hesabda təsdiqlənməlidir. `pairs.py` paketin həcmini, qiymətini və müddətini birlikdə tutuşdurur: 6 GB-ın qiyməti 3 GB üçün keçmir. Keçməsə, bir dəfə yenidən soruşulur, yenə keçməsə, cavab göndərilmir.
5. `payment.py` təklifi, bölgünü və nəticəni yazır. Model bu mətnləri yazmır.

Alış yalnız bunların hamısı doğru olanda gedir: əvvəlki cavabda təklif göstərilib, razılıq birmənalıdır, mesajda yeni şərt və sual yoxdur, pulqabı qadağan edilməyib, hesabın versiyası və qalıqları dəyişməyib.

Nəticə itəndə (503, bağlantı) qəbz `GET /account` ilə yoxlanılır. Yenə aydın deyilsə, növbəti mesajda hesabın versiyası alışın olub-olmadığını göstərir. İkinci ödəniş göndərilmir.

Giriş kodu modelə, jurnala və bazaya yazılmır, təkrarı tanımaq üçün yalnız SHA-256 izi saxlanır. Kart nömrəsinə bənzər rəqəmlər modelə getməzdən əvvəl gizlədilir.

## RAG

| Hissə | Nə daxildir | Harada göndərilir |
|---|---|---|
| Daimi (`HOT`, 35 bölmə) | satılan paket və tariflər, alış qaydaları, bağlı xətt, dəstək | sistem mesajında, keşdən oxunur |
| Axtarılan (12 bölmə) | qalan bütün baza | mesajla birlikdə |
| Davam | abunəçinin öz tarifi və son cavabların mənbələri (ən çox 4) | mesajla birlikdə |

- **Axtarış:** üç sıralama RRF ilə birləşdirilir: tam sözlər (BM25), üçhərfli hissələr (yazı səhvi, şəkilçi) və məna (vektor bazası). Kiril yazısı latına çevrilir. Hazır söz lüğəti yoxdur.
- **Vektor bazası:** `vectors.py`, sqlite-vec, bir fayl (`vectors.sqlite3`), ayrıca server istəmir. Vektorları `multilingual-e5-small` bu kompüterdə hesablayır, mesaj bunun üçün heç yerə göndərilmir. Baza dəyişəndə yalnız yeni və dəyişmiş bölmələr yenidən hesablanır.
- **İkinci axtarış:** lazım olan fakt gəlməyibsə, model bazanın mündəricatından uyğun başlıqları seçir və proqram bir dəfə daha geniş axtarır. Vaxt çatmasa, müştəri dəstəyə yönəldilir.
- **Yoxlama:** modelə göstərilməyən bölmə, qiymət və kod sübut sayılmır.
- **Ölçü:** `python measure_retrieval.py` (pulsuz) RAG-ı 212 öz sualımızda, onların səhv yazılmış variantında və 11 açıq sualda yoxlayır. `AYLA_RAG=off` müqayisə üçün bütün bazanı göndərir.
- **Böyük baza:** söz indeksi tərsinədir. Vektor axtarışı 50 000 süni vektorda təxminən 35 ms çəkir. Milyonlarla bölmə üçün yalnız `VectorDB` sinfini ayrıca vektor serveri ilə əvəz etmək lazımdır.
- **Yaddaş:** embedding ilə proses 540–620 MB tutur, serverdə ən azı 1 GB seçin. `AYLA_EMBED=0` onu söndürür, söz axtarışı tək işləyir. `/health` cavabında `search`: `hybrid`, `words` və ya `full`.

Baza dəyişəndə JSONL faylını əvəz edin və `python -m unittest test_retrieval` işlədin. Yeni satılan məhsulun kodunu `HOT` siyahısına əlavə edin.

## Əlavə funksiya: Pulum hara gedir?

“Balansımdan hər gün 35 qəpik gedir” yazın. `charges.py` bilik bazasındakı 30 abunə qiymətini və onların 2–3-lük birləşmələrini yoxlayır, uyğun xidməti, dayandırma kodunu, 30 günlük və illik xərci göstərir. SMS göndərən nömrə və ya xidmətin adı deyiləndə siyahı daralır. Səhifədə kart açılır, SMS mətni kopyalanır, bir xidməti və şirkətin bütün xidmətlərini dayandırmaq ayrıca göstərilir. Hesabda çıxılma tarixçəsi olmadığı üçün nəticə ehtimal kimi deyilir.

## Əlavə funksiya: Büdcəmə uyğun seçim

Səhifədə büdcə, internet və danışıq sürüşdürücüləri var. `budget.py` 8 DigiMax və Premium+ tarifini 6 əlavə paketlə birlikdə müqayisə edir: ən ucuz, ən çox internet verən və tarif dəyişmədən mümkün variant. Bütün müddətlər 28 günə bölünür, ildə 13 ödəniş sayılır. Hesab modelsiz aparılır, qiymətləri `test_budget.py` bilik bazası ilə tutuşdurur. Heç nə aktivləşdirmir: kodu göstərir və ya çatda təklif istəyir.

## Server

```powershell
.\.venv\Scripts\python.exe run.py
```

`PORT` və `HOST` mühit dəyişənləri dəstəklənir, `Dockerfile` hazırdır. HTTPS, bir proses (worker) və dayanmadan işləyən server lazımdır. Çat səhifəsi öz lokal simulyatorunu işlədir və o, internetə çıxmır. Səhifədə gündə 100 mesaj limiti var (`AYLA_UI_DAILY`), `/chat` bu limitə daxil deyil.

Təhvil faylları: `python package.py T07 "Komanda adı" https://ünvan/chat` əmri `T07.zip` və `T07.txt` yaradır. `.env`, bazalar və `.venv` arxivə düşmür.

## Məhdudiyyətlər

- Yalnız üç paket alına bilir. Tarif dəyişmək, ləğv və yükləmə üçün kod göstərilir, əməliyyat aparılmır.
- Rəqəm və kod yoxlanılır, amma cümlənin mənasını proqram sübut edə bilmir. Bunu `eval_live.py` ilə ölçürük.

## Hazır işlər

HackProp dəstindən: `service.py`, `hp_client.py`, `practice.py`, `check_public.py`, sınaq JSON-ları, `kb/`, `API.md`, `Numuneler.md`. Kitabxanalar: FastAPI, Uvicorn, Pydantic, Anthropic SDK. NumPy, ONNX Runtime, Tokenizers, sqlite-vec. Embedding modeli: `intfloat/multilingual-e5-small` (MIT). Kod AI köməyi ilə yazılıb.
