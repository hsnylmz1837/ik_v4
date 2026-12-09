# Personel ve Puantaj

Python 3.12 ve Streamlit ile çalışan Türkçe İK senaryo uygulaması. Örnek veri ilk açılışta üretilir. Kurulum için SQL dosyası veya Excel içe aktarmak gerekmez.

## GitHub ve Streamlit Community Cloud

1. Paketi bilgisayarda açın. **app.py, core.py, storage.py, imports.py, reports.py, requirements.txt, KILAVUZ.md ve assets klasörünü** aynı yapıda bir GitHub reposuna yükleyin. Kalan proje dosyalarını da koruyun. ZIP dosyasının kendisini yüklemek uygulamayı kurmaz.
2. Streamlit Community Cloud → Create app → GitHub reposu ve branch seçin. Ana dosya yolu, dosyalar depo kökündeyse **app.py**, klasörüyle yüklediyseniz **ik_paneli/app.py** olur. Python versiyonu **3.12**. Deploy ile başlatın.
3. İlk denemede Secrets boş kalabilir. Ekrandaki **Kılavuz** menüsünü açın. Sol panelden rol, işveren ve senaryo tarihi değiştirilebilir. Bu seçenekler sentetik veriyle test içindir.
4. İlk deneme için **Çağdaş Makina / Çalışan / P001** seçin. 10–11 Aralık izin talebi açın. Rolü Kaynak birim müdürüne geçirip onaylayın. Senaryo tarihini 12 Aralık yaparak erken dönüşü ve iki PDF’yi deneyin.
5. Aralık Excel dosyası taslak olarak alınabilir. Tüm ayı tamamlanmış örnek için Kasım 2026'yı kullanın. Oluşturulan dosyalar GitHub'a yazılmaz.

[Streamlit dağıtım belgesi](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

## Yerel çalıştırma

Proje klasöründe:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Standart demo her tarayıcı oturumuna kendine ait geçici SQLite veritabanı açar. Aynı oturumda gezinirken işlemler korunur. Kalıcı tek kullanıcılı yerel denemede başlatmadan önce PowerShell'de `$env:IK_DEMO_DB="C:\ik-deneme\ornek.sqlite"` veya Linux'ta `export IK_DEMO_DB="$PWD/deneme.sqlite"` ayarlayın. Üst klasör mevcut olmalı. Demo kimliği seçilebilir olduğundan bu paylaşımlı yolu yalnız kendi bilgisayarınızda ve deneme verisiyle kullanın. Kendi yerel testinizi yedeklemek için uygulamayı kapatıp veritabanı dosyasının kopyasını alın.

## Kalıcı, yetkilendirilmiş ekip pilotu

Ayrı bir boş PostgreSQL veritabanı ve OIDC kimlik sağlayıcısı kullanılır. İlk kurulum sentetik personel ve hareketleri oluşturur. Gerçek çalışan geçişi için ayrı bir veri taşıma ve kabul çalışması gerekir. Pilot modu kişiye atanmış rol ve şirketle açılır, gerçek İstanbul tarihini kullanır. Rol/tarih değiştirmeli örnekler standart demoda çalıştırılır.

Streamlit Secrets örneği (aşağıdaki yer tutucuları değiştirin). Parola, sertifika veya Secrets dosyasını GitHub'a yüklemeyin. Kimlik sağlayıcıda callback URL'yi birebir kaydedin.

```toml
mode = "pilot"
database_url = "postgresql://KULLANICI:PAROLA@SUNUCU/ik_pilot?sslmode=require"

[auth]
redirect_uri = "https://UYGULAMA.streamlit.app/oauth2callback"
cookie_secret = "UZUN_RASTGELE_BIR_DEGER"
client_id = "OIDC_CLIENT_ID"
client_secret = "OIDC_CLIENT_SECRET"
server_metadata_url = "https://KIMLIK_SAGLAYICI/.well-known/openid-configuration"

[users."SAGLAYICIDAKI_CALISAN_SUB"]
role = "Çalışan"
company = "Çağdaş Makina"
emp = "P001"

[users."SAGLAYICIDAKI_MUDUR_SUB"]
role = "Birim müdürü"
company = "Çağdaş Makina"
dept = "Kaynak"

[users."SAGLAYICIDAKI_IK_SUB"]
role = "İK"
company = "Çağdaş Makina"
```

Diğer roller **Teknik servis müdürü**, **Muhasebe**, **İdari işler**, **Depo**. Her kullanıcı tek işveren kapsamına atanır. Birim müdürüne birim, çalışana sicil gereklidir. Teknik servis müdürü otomatik Teknik Servis birimine yönelir. Sağlayıcı izin listesinde olmayan hesap durdurulur. Pilot bağlantısı ilk kurulumda tablo/fonksiyon/tetikleyici oluşturma yetkisi gerektirir. Veritabanı sahibi için ayrı erişim, şifreli yedek ve geri yükleme testi planlayın. Kalıcı veri yalnız yerel dosyaya dayandırılmamalıdır. OIDC ve harici veritabanı ayarlarını önce ayrı test ortamında deneyin.

[Streamlit kimlik doğrulama belgesi](https://docs.streamlit.io/develop/concepts/connections/authentication)

## Kontrol ve test

```bash
python -m unittest -v
```

Otomatik kontroller sentetik kadroyu, takvimi, veri aktarımı ve tekrar yüklemeyi, PDF/Excel üretimini, izin ve kart akışlarını, aylık kapanışı ve menülerin açılmasını kapsar. Testler SQLite tabanlıdır. İşlem geçmişinde revizyon denetimi yapılır. Eşzamanlı bir işlem kaydı eskittiyse ekran yenilenerek tekrar değerlendirilir. Kapanış Excel dosyası birebir saklanır. Kullanıcı ekranından kalıcı silme yoktur.

## Canlı kullanım sınırı

Bu sürüm senaryo çalıştırmak ve firma kabulü için hazırlanmıştır. Kesin bordro, yasal uygunluk belgelendirmesi, güvenli e-imza, canlı SGK, catering, gerçek PDKS sürücüsü veya otomatik Teams gönderimi içermez. Çalışma ve tatil politikalarını, haftalık fazla çalışma ve dinlenme sınırlarını, izin hak edişlerini, çalışan bazlı sözleşmeleri, resmî tatil çalışmalarını ve yarım gün kurallarını bordro/avukatla doğrulayın. İzin ispatı ve belge saklama süreçlerinde imzalı asıllar ayrıca izlenir. Yetkili imha, yedeklerin yaşam döngüsü ve uyuşmazlıkta saklama firma prosedürüne bağlanmalıdır. Kapanmış dönemde düzeltme için muhasebe gerekçeli açma talebi oluşturur, İK onaylar. Önceki kesin dosya korunur.
