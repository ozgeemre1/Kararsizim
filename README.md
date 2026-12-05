# Kararsızım

**Kararsızım**, insanların kararsız kaldıkları konularda anonim olarak
topluluktan fikir alabildiği sosyal oylama platformudur. Kısa bir anket
oluşturun, seçenekleri paylaşın ve topluluğun tercihlerini görün.

## İlham ve Katkılar

Bu projenin temel iskeleti Atıl Samancıoğlu'nun Udemy'deki Django eğitiminden ilham alınarak oluşturulmuştur. Eğitimin ötesine geçilerek aşağıdaki özellikler tarafımdan eklenmiştir.

## Benim Eklediklerim

| Özellik | Ne işe yarar |
|---|---|
| Supabase PostgreSQL | Canlı, yönetilen veritabanı (yerelde SQLite) |
| Vercel dağıtımı | Serverless canlı yayın, build sırasında otomatik migration |
| Kullanıcı hesabı ve "Anketlerim" paneli | Kullanıcılar kendi anketlerini ve sonuçlarını takip eder |
| Mükerrer oy koruması | Oturum, çerez ve kullanıcı hesabı kontrolü |
| 🪙 Yazı-tura | Oylar eşit kalınca anket sahibi kararı şansa bırakabilir |
| 🌙 Karanlık mod | Tema tercihi hatırlanır |
| 🚦 Rate limiting | Oy, anket oluşturma, yazı-tura ve giriş için veritabanı tabanlı istek sınırı |
| 🔐 Brute force koruması | Aynı kullanıcı adı ve IP'den art arda hatalı girişte geçici kilit |
| Güvenli yapılandırma | `SECRET_KEY` ve `DATABASE_URL` sadece ortam değişkeninden okunur |

## Özellikler

- Hesap oluşturmadan, anonim olarak oy kullanma
- Django oturumu, çerez ve kullanıcı hesabı kontrolüyle mükerrer oy engelleme
- 2–5 seçenekli anket oluşturma; seçenek başına en fazla 100 karakter
- Oy sayılarını ve yüzdelerini görüntüleme
- Giriş yapan kullanıcılar için kendi anketlerini ve sonuçlarını gösteren
  **Anketlerim** paneli
- Anket bağlantısını kopyalayıp paylaşma
- Anket oluşturma için kullanıcı başına saatlik sınır
- CSRF korumalı oy ve anket işlemleri
- Oy verme, anket oluşturma, yazı-tura ve kimlik doğrulama için istek sınırları

## Teknolojiler

- Python 3.14+
- Django 5.x
- Supabase PostgreSQL (bağlantı yalnızca ortam değişkeniyle yapılandırılır)
- Vercel
- HTML, CSS ve vanilla JavaScript
- WhiteNoise ile sıkıştırılmış statik dosyalar; Vercel üretimde statik
  içerikleri CDN üzerinden sunar

## Yerel geliştirme

Python 3.14 kurulu olduğundan emin olun. PowerShell'de proje kök dizininde:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:DATABASE_URL = "sqlite:///db.sqlite3"
python manage.py migrate
python manage.py createcachetable
python manage.py runserver
```

`DATABASE_URL` yalnızca geçerli PowerShell oturumu için ayarlanır; yerel SQLite
varsayılan geliştirme veritabanıdır. Supabase bağlantısı gerekiyorsa PostgreSQL
URL'sini ortam değişkeni olarak sağlayın; kimlik bilgilerini kaynak koda veya
Git'e eklemeyin.
`createcachetable` komutu, veritabanı tabanlı rate limit önbelleği için
`rate_limit_cache` tablosunu oluşturur; yeni bir veritabanı kurulumunda
migration'lardan sonra bir kez çalıştırın. Vercel build'i production veritabanı
ayarlandığında bu komutu migration'lardan sonra otomatik çalıştırır.

Rate limit eşikleri: oy verme 10/dakika/IP, anket oluşturma 5/saat/kullanıcı,
yazı-tura 5/dakika/kullanıcı, giriş ve kayıt 10/dakika/IP. Ek olarak girişte
aynı kullanıcı adı ve IP birleşimi 15 dakika içinde 5 başarısız denemeden sonra
15 dakika boyunca 429 yanıtı alır; başarılı giriş bu sayacı sıfırlar. Sayaçlar
`DatabaseCache` ile veritabanında tutulur; yerel `DEBUG=True` ortamında limit
uygulaması varsayılan olarak kapalıdır.

## Demo anketleri

Üç Türkçe demo anketi yerel SQLite veritabanına eklemek için önce yukarıdaki
yerel veritabanı ayarını yapın ve ardından:

```powershell
python manage.py seed_demo_polls
```

Komut tekrar çalıştırıldığında mevcut demo anketlerini çoğaltmaz. Demo sahibi
`demo` giriş yapamayan bir hesaptır. Bu komut production/Supabase veritabanına
veya Vercel build/deploy işlemine eklenmemelidir.

## Testler ve statik dosyalar

```powershell
$env:DATABASE_URL = "sqlite:///db.sqlite3"
python manage.py test
python manage.py collectstatic --noinput
```

Vercel build'i önce veritabanına bağlanmadan statik dosyaları toplar, ardından
`DATABASE_URL` tanımlıysa production veritabanı migrasyonlarını uygular. Build
demo verisi eklemez. Ayrıntılar için
[`docs/deployment.md`](docs/deployment.md) dosyasına bakın.

## Lisans

MIT Lisansı. Ayrıntılar için `LICENSE` dosyasına bakın.
