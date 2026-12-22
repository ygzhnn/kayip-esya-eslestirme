# Elle test rehberi

Sistemi hiç görmemiş biri bu rehberle uygulamayı açıp baştan sona deneyebilir. Adımları sırayla yapın. Her adımda
✅ ile başlayan satırda yazanı ekranda görüyorsanız o adım geçmiştir.

Hepsi yaklaşık yarım saat sürer. Vaktiniz azsa 1. ve 2. bölümden sonra yalnızca
[Test 1](#test-1-kayıp-anahtarlık)'i yapın, sistemin bütün yolunu gösterir.

1. [Uygulamayı açın](#1-uygulamayı-açın)
2. [Pencereleri hazırlayın](#2-pencereleri-hazırlayın)
3. [Test 1: Kayıp anahtarlık](#test-1-kayıp-anahtarlık)
4. [Test 2: Fotoğrafsız ilan, birbirine benzeyen iki kartlık](#test-2-fotoğrafsız-ilan-birbirine-benzeyen-iki-kartlık)
5. [Test 3: Adayı çıkmayan şemsiye](#test-3-adayı-çıkmayan-şemsiye)
6. [Test 4: Hatalı kullanım ve güvenlik](#test-4-hatalı-kullanım-ve-güvenlik)
7. [Sonuç tablosu](#sonuç-tablosu)
8. [Sorun çıkarsa](#sorun-çıkarsa)

## Sistem ne yapar?

1. Eşyasını kaybeden kişi ilan verir ve e-posta adresini yazar. Hesap açmaz.
2. Görevli, bulunan eşyayı fotoğrafıyla kaydeder.
3. Yapay zekâ ilanı eşyalarla karşılaştırır, benzeyenleri yalnızca görevliye gösterir.
4. Görevli doğru eşyayı seçer, ilan sahibine e-posta gider.

Testte iki kişiyi de siz oynayacaksınız: **eşyasını kaybeden kişi** ve **görevli**.

## Gerekenler

- Docker Desktop kurulu bir Windows bilgisayar (uygulama Docker'ın içinde çalışır)
- `kayip-esya-eslestirme` proje klasörü
- Chrome ya da Edge
- Açıp bakabileceğiniz bir e-posta adresi; bildirimler oraya gelecek

Proje bu bilgisayarda hiç çalıştırılmadıysa önce [README'deki kurulumu](../README.md#docker-ile-önerilen) yapın.
Bir kez yapmak yeter.

## 1. Uygulamayı açın

1. **Docker Desktop'ı başlatın.** Başlat menüsüne `Docker Desktop` yazıp Enter'a basın. Pencerenin sol altında
   **Engine running** yazana kadar bekleyin, bir iki dakika sürebilir.
2. **Proje klasörünü açın.** İçinde `docs`, `src` ve `docker-compose.yml` görünmeli. GitHub Desktop kullanıyorsanız
   üst menüden Repository > Show in Explorer ile de açılır.
3. **Komut penceresini açın.** Klasör penceresinin üstündeki adres çubuğuna tıklayın, oradaki yazıyı silip
   `powershell` yazın ve Enter'a basın (resimde 1).
4. **Uygulamayı başlatın.** Açılan pencereye aşağıdaki satırı yazıp Enter'a basın (resimde 2). Kopyaladıysanız
   pencerenin içine sağ tıklayınca yapışır.

   ```
   docker compose up -d
   ```

   ✅ İki satır çıkar, sonlarında `Started` ya da `Running` yazar.
5. Yarım dakika bekleyin, sonra tarayıcıda <http://localhost:8000> adresini açın.

   ✅ "Kaybettiğiniz eşyayı birlikte bulalım" yazan sayfa açılır.

Komut penceresini kapatmayın, birazdan bir kez daha gerekecek. Bir şey ters giderse
[Sorun çıkarsa](#sorun-çıkarsa) bölümüne bakın.

![Çizim: klasör penceresinin adres çubuğuna powershell yazılıyor, açılan pencerede docker compose up -d çalıştırılıyor](images/test/0-komut-penceresi.jpg)

## 2. Pencereleri hazırlayın

İki kişi birbirine karışmasın diye iki ayrı tarayıcı penceresi kullanın:

| Pencere | Kim | Nasıl açılır |
|---|---|---|
| 🟡 **1. pencere** | Eşyasını kaybeden kişi | Az önce açtığınız pencere |
| 🟢 **2. pencere** | Görevli | **Ctrl + Shift + N** ile gizli pencere açın, <http://localhost:8000> adresine gidin |

Pencereleri yan yana koymak için birinde **Windows + sol ok**, diğerinde **Windows + sağ ok** tuşlarına basın.
Rehberde 🟡 gördüğünüz adımı 1. pencerede, 🟢 gördüğünüz adımı 2. pencerede yapın.

![Ana sayfa: 1 numara Kayıp ilanı ver düğmesi, 2 numara Görevli girişi](images/test/1-ana-sayfa.jpg)

### 🟢 Görevli olarak girin

1. Sağ üstteki **Görevli girişi**'ne basın (resimde 2).
2. E-posta alanına `gorevli@example.com` yazın.
3. Şifre için komut penceresine aşağıdaki satırı yazıp Enter'a basın. Çıkan satırda tırnak içindeki yazı şifredir,
   tırnakları yazmayın.

   ```
   Select-String '^PASSWORD' scripts\seed_demo.py
   ```
4. **Giriş yap**'a basın.

   ✅ **Eşleşmeler** sayfası açılır. Üstte **Eşleşmeler**, **Eşyalar**, **İlanlar** ve **Ara** menüsü görünür.

"E-posta veya şifre hatalı." yazarsa bu kurulumda hazır hesap yoktur. Komut penceresinde kendinize bir hesap açın:

```
docker compose exec app python scripts/create_staff.py test@ornek.com "Test Görevlisi"
```

`Şifre:` yazınca en az 8 karakterlik bir şifre yazıp Enter'a basın. Yazarken ekranda görünmez, bu normaldir.
`Görevli hesabı açıldı.` yazınca `test@ornek.com` ve bu şifreyle girin.

### 🟢 Depoda üç eşya hazır olsun

Üst menüden **Eşyalar**'a basın. Aşağıdaki üç eşya listedeyse ve üçünün de altında **Depoda** yazıyorsa
[Test 1](#test-1-kayıp-anahtarlık)'e geçin. Listede başka eşyalar da olabilir, onlara dokunmayın.

Eksik olan varsa **Eşya kaydet** düğmesiyle ekleyin. Fotoğraflar proje klasöründe `docs\test-fotograflari` içindedir.

| Eşya adı | Fotoğraf | Kategori | Bulunduğu yer | Bulunma tarihi |
|---|---|---|---|---|
| `Siyah kartlık` | hazirlik-siyah-kartlik.jpg | Cüzdan / kartlık | `A blok koridoru` | 20.12.2026 |
| `Çizikli siyah kartlık` | hazirlik-cizikli-kartlik.jpg | Cüzdan / kartlık | `Kafeterya` | 20.12.2026 |
| `Puantiyeli şemsiye` | hazirlik-semsiye.jpg | Şemsiye | `Giriş holü` | 20.12.2026 |

## Test 1: Kayıp anahtarlık

**Neyi dener:** ilan vermekten eşyanın teslimine kadar bütün yolu.

### 1.1 🟡 İlan verin

1. **Kayıp ilanı ver**'e basın.
2. Formu resimdeki numaralara göre doldurun:

   | No | Alan | Ne yapılacak |
   |---|---|---|
   | 1 | Fotoğraf | Kutuya tıklayın, `docs\test-fotograflari` klasöründen **1-kayip-anahtarlik.jpg** dosyasını seçin |
   | 2 | Tarif | `Metal halkada iki gümüş anahtar ve turuncu gagalı sarı ördek var` |
   | 3 | Kategori | Anahtar |
   | 4 | Nerede kaybettiniz? | `Kütüphane` |
   | 5 | En erken tarih | **Dünün** tarihi. En geç tarih boş kalsın |
   | 6 | E-posta adresiniz | **Kendi adresiniz**, resimdeki değil |
3. **İlanı yayınla**'ya basın (7).

   ✅ Üstte "İlanınız alındı.", aşağıda "Eşleşme olursa e-posta ile bilgilendirileceksiniz." yazar.

Bu sayfayı açık bırakın. Adresi yalnızca bu ilana özeldir; ilan sahibi ilanına hep bu adresle girer.

![Doldurulmuş ilan formu, alanlar 1'den 7'ye numaralı](images/test/2-ilan-formu.jpg)

### 1.2 🟢 Bulunan eşyayı kaydedin

1. **Eşya kaydet**'e basın.
2. Formu doldurun, Not alanı boş kalabilir:

   | No | Alan | Ne yapılacak |
   |---|---|---|
   | 1 | Fotoğraf | **1-bulunan-anahtarlik.jpg** dosyasını seçin |
   | 2 | Eşya adı | `Sarı ördekli anahtarlık` |
   | 3 | Kategori | Anahtar |
   | 4 | Bulunduğu yer | `Ana giriş önü` |
   | 5 | Bulunma tarihi | Bugünün tarihi hazır gelir, dokunmayın |
3. **Eşyayı kaydet**'e basın (6).

   ✅ "Sarı ördekli anahtarlık kaydedildi. Açık ilanlarla karşılaştırılıyor." yazar.

![Doldurulmuş eşya kayıt formu, alanlar 1'den 6'ya numaralı](images/test/3-esya-formu.jpg)

### 1.3 🟡 İlan sahibi ne görüyor?

1. 10 saniye bekleyin, ilan sayfasını **F5** tuşuyla yenileyin.

   ✅ Yazı değişmez (1). Sistem anahtarlığı ilana aday gösterdi ama görevli daha onaylamadı, bu yüzden ilan sahibine
   bir şey söylenmez.

   ✅ Bulunan eşyanın adı, yeri ve fotoğrafı **görünmez**. Böylece kimse başkasının eşyasını görüp "bu benim" diyemez.

![İlanın sayfası: eşleşme olursa e-posta ile bilgilendirileceksiniz yazıyor](images/test/4-ilan-sayfasi.jpg)

### 1.4 🟢 Eşleştirin

1. Üst menüden **Eşleşmeler**'e basın.

   ✅ Solda ilanınız (1), yanında bulunan anahtarlık (2) görünür. Fotoğrafın üstünde yaklaşık "%97 benzer" yazar.
2. İki fotoğrafı karşılaştırın: ördek de anahtarlar da aynı.
3. **Bununla eşleştir**'e basın (3), çıkan soruya **Tamam** deyin.

   ✅ "Sarı ördekli anahtarlık eşleştirildi" ile başlayan yazıda e-postanın adresinize gönderildiği yazar.

Sayfada sizin e-posta adresinizin yazmadığı kayıtlar da varsa onlara dokunmayın.

![Eşleşmeler sayfası: solda ilan, yanında aday eşya ve Bununla eşleştir düğmesi](images/test/5-eslesme.jpg)

### 1.5 E-posta ve teslim kodu

1. E-posta kutunuzu açın. Bir iki dakika içinde gelmezse Spam ya da Gereksiz klasörüne bakın.

   ✅ "Eşyanızı teslim alabilirsiniz" konulu iletide eşyanın fotoğrafı, yeri ve 6 haneli **teslim kodu** vardır.
2. 🟡 İlan sayfasını **F5** ile yenileyin.

   ✅ "Görevli eşyanızı buldu." yazar. E-postadaki kodun **aynısı** ve artık eşyanın fotoğrafı da görünür.

İletideki **İlanı aç** düğmesi telefonda çalışmaz, çünkü uygulama yalnızca bu bilgisayarda açılır.
Projeyi yeni kurduysanız ve e-posta ayarı yapmadıysanız iletiler gerçek kutunuza gitmez,
<http://localhost:8025> adresindeki deneme kutusunda görünür.

![Solda gelen e-posta, sağda ilanın sayfası; ikisinde de aynı teslim kodu](images/test/6-teslim-kodu.jpg)

### 1.6 🟢 Teslim edin

1. **Eşleşmeler** sayfasının altındaki **Teslim bekleyenler** bölümünde anahtarlığı bulun.

   ✅ Aynı teslim kodu burada da yazar (1). Gerçekte görevli bu kodu, eşyayı almaya gelen kişiye sorar.
2. **Teslim edildi**'ye basın (2), çıkan soruya **Tamam** deyin.

   ✅ "Sarı ördekli anahtarlık teslim edildi olarak işaretlendi." yazar.
3. 🟡 İlan sayfasını **F5** ile yenileyin.

   ✅ "Eşyanız teslim edildi." yazar.

![Teslim bekleyenler: teslim kodu ve Teslim edildi düğmesi](images/test/7-teslim-bekleyenler.jpg)

## Test 2: Fotoğrafsız ilan, birbirine benzeyen iki kartlık

**Neyi dener:** fotoğraf olmadan, yalnızca tarifle eşleşmeyi. Puanı en yüksek eşya yanlış olabilir; bu yüzden kararı
görevli verir ve yanlış karar geri alınabilir.

### 2.1 🟡 Fotoğrafsız ilan verin

1. **Yeni ilan ver**'e basın.

   ✅ Tarif alanında, fotoğrafı olmayan kişinin neleri yazması gerektiği görünür (resimde 1).
2. Kısa bir tarif yetiyor mu, deneyin: Tarif alanına `siyah kartlık` yazıp (2) **İlanı yayınla**'ya basın (3).

   ✅ Form gitmez, tarayıcı "Fotoğraf yoksa en az 5 kelimeyle tarif edin" diye uyarır.
3. Formu ayrıntılı bir tarifle doldurun:

   | Alan | Ne yapılacak |
   |---|---|
   | Fotoğraf | Boş bırakın |
   | Tarif | `Siyah deri kartlık. Sağ altında çapa işareti, sol altında iki çizik var` |
   | Kategori | Cüzdan / kartlık |
   | Nerede kaybettiniz? | `Kafeterya` |
   | En erken tarih | **18.12.2026** (tam bu tarih) |
   | E-posta adresiniz | Kendi adresiniz |
4. **İlanı yayınla**'ya basın.

   ✅ "İlanınız alındı." yazar. Adayları yalnızca görevli görür.

![Fotoğrafsız ilan formu: neleri yazmak gerektiğini söyleyen kutu, tarif alanı ve İlanı yayınla düğmesi](images/test/8-fotografsiz-ilan.jpg)

### 2.2 🟢 Doğru kartlığı seçin

1. **Eşleşmeler**'e basın. Başka ilanlar da varsa yalnızca az önce verdiğiniz, çapa işaretli ilana bakın.

   ✅ "Bu eşyalar birbirine çok benziyor." uyarısı (1) ve iki aday görünür: **Siyah kartlık** yaklaşık %73,
   **Çizikli siyah kartlık** yaklaşık %67.
2. Fotoğraflara tıklayın, büyük hâli yeni sekmede açılır. İşaretlere bakın (resimde sarı daireler): birinde **yıldız**,
   diğerinde **çapa ve iki çizik** var. İlanda çapa ve çizik yazıyordu, yani puanı düşük olan doğru.
3. **Siyah kartlık**'ın altındaki **Bu eşya değil**'e basın (2).

   ✅ "Aday elendi." yazar, ekranda yalnızca Çizikli siyah kartlık kalır.
4. **Çizikli siyah kartlık**'ın altındaki **Bununla eşleştir**'e basın (3), soruya **Tamam** deyin.

   ✅ "Çizikli siyah kartlık eşleştirildi" yazar, kutunuza yeni bir e-posta gelir.

![İki benzer kartlık: birinde yıldız, diğerinde çapa ve iki çizik; üstte sarı uyarı](images/test/9-benzer-esyalar.jpg)

### 2.3 🟢 Kararı geri alın

1. **Teslim bekleyenler** bölümünde Çizikli siyah kartlık'ın satırındaki **Geri al**'a basın, soruya **Tamam** deyin.

   ✅ "Eşleşme geri alındı, ilan yeniden açık." yazar.

   ✅ Kutunuza "Eşleşme geri alındı" konulu bir e-posta gelir. İçinde "lütfen teslim almaya gelmeyin" yazar, kod yoktur.
2. 🟡 İlan sayfasını **F5** ile yenileyin.

   ✅ Kod ve eşya kaybolur, yeniden "Eşleşme olursa e-posta ile bilgilendirileceksiniz." yazar.

### 2.4 🟡 İlanı kapatıp silin

1. **İlanı kapat**'a basın, soruya **Tamam** deyin.

   ✅ "İlan kapatıldı." yazar.
2. **Sil**'e basın, soruya **Tamam** deyin.

   ✅ "İlan silindi." yazar ve boş ilan formu açılır.

## Test 3: Adayı çıkmayan şemsiye

**Neyi dener:** sistem aday bulamadığında görevlinin eşyayı kendisinin arayıp eşleştirebilmesini.

### 3.1 🟡 Tarihi yanlış bir ilan verin

1. Açık olan boş formu doldurun. Kapattıysanız ana sayfadaki **Kayıp ilanı ver** düğmesiyle yeniden açın.

   | Alan | Ne yapılacak |
   |---|---|
   | Fotoğraf | Boş bırakın |
   | Tarif | `Lacivert üzerine beyaz puantiyeli, kırmızı saplı katlanır şemsiye` |
   | Kategori | Şemsiye |
   | Nerede kaybettiniz? | `Giriş holü` |
   | En erken tarih | **Bugünün** tarihi |
   | E-posta adresiniz | Kendi adresiniz |
2. **İlanı yayınla**'ya basın.

   ✅ "İlanınız alındı." yazar.

### 3.2 🟢 Şemsiyeyi kendiniz bulun

1. Üst menüden **İlanlar**'a basın.

   ✅ En üstteki şemsiye ilanında "Aday yok" yazar. Şemsiye depoda ama bugünden önce bulunmuş; sistem, kayıp tarihinden
   önce bulunan eşyaları karşılaştırmaz. Yani ilan sahibi tarihi yanlış hatırlıyor.
2. Bu ilandaki **Depoda ara**'ya basın.

   ✅ Puantiyeli şemsiye yaklaşık "%84 benzer" olarak çıkar. Altında kırmızıyla "İlandaki kayıp tarihinden önce bulunmuş"
   yazar (1).
3. **Bununla eşleştir**'e basın (2), soruya **Tamam** deyin.

   ✅ "Puantiyeli şemsiye eşleştirildi" yazar, kutunuza e-posta gelir.
4. Şemsiyenin satırındaki **Geri al**'a basın, soruya **Tamam** deyin. Şemsiye depoya döner, böylece testi sonra
   yeniden yapabilirsiniz.

   ✅ "Eşleşme geri alındı, ilan yeniden açık." yazar.

![İlan için eşya arama sayfası: şemsiye, tarih uyarısı ve Bununla eşleştir düğmesi](images/test/10-depoda-ara.jpg)

### 3.3 🟢 İlanı görevli olarak kapatın

İlan sahibi ilanının adresini kaybederse görevli onun yerine kapatıp silebilir.

1. **İlanlar**'a basın. Şemsiye ilanında **İlanı kapat**'a basın, soruya **Tamam** deyin.

   ✅ "İlan kapatıldı." yazar.
2. Aynı ilanda **Sil**'e basın, soruya **Tamam** deyin.

   ✅ "İlan silindi." yazar.
3. 🟡 Şemsiye ilanının sayfasını **F5** ile yenileyin.

   ✅ "İlan bulunamadı." yazar.

## Test 4: Hatalı kullanım ve güvenlik

| No | Pencere | Ne yapın | Ne görmelisiniz |
|---|---|---|---|
| 1 | 🟡 | <http://localhost:8000/lost/new> adresini açın, 1-kayip-anahtarlik.jpg fotoğrafını seçin, başka bir şey yazmadan **İlanı yayınla**'ya basın | Form gitmez, tarayıcı Kategori alanında uyarır. Fotoğraf olduğu için tarif istenmez |
| 2 | 🟡 | Kategori ve en erken tarihi seçin, e-postaya `deneme@` yazıp **İlanı yayınla**'ya basın | Form gitmez, tarayıcı e-posta alanında uyarır |
| 3 | 🟡 | <http://localhost:8000/staff/matches> adresini açın | "Bu sayfa görevliler içindir, giriş yapın." |
| 4 | 🟡 | <http://localhost:8000/lost/deneme> adresini açın | "İlan bulunamadı." Başkasının ilanına tahminle girilemez |
| 5 | 🟢 | **Çıkış**'a basın, **Görevli girişi**'nde yanlış bir şifre yazın | "E-posta veya şifre hatalı." |

Son satırı bir iki kez denemek yeter: 10 hatalı girişten sonra giriş 15 dakika kapanır.

## İsterseniz: kendi eşyanızla deneyin

Testteki fotoğraflar yapaydır. Gerçek bir eşyayla denemek için:

1. Anahtarlık, cüzdan ya da matara gibi bir eşyanın iki fotoğrafını çekin: biri masanın üstünde, diğeri başka bir yerde
   ve başka bir açıdan. Eşya karenin çoğunu doldursun.
2. Fotoğrafları bilgisayara aktarın. JPG, PNG ya da WEBP olmalı; iPhone'un HEIC fotoğrafları açılmaz.
3. Test 1'i bu fotoğraflarla yapın: birini ilana, diğerini bulunan eşyaya koyun. **Bununla eşleştir**'e basmadan önce
   durun.
4. Aynı eşya için bir de fotoğrafsız ilan verin, yalnızca tarif yazın. Bunu eşleştirmeden önce yapın, çünkü eşleştirilen
   eşya başka ilanlara aday olmaz.
5. İki ilanda da doğru eşya kaçıncı sırada çıktı, puanı kaç oldu, not edin.

## Bitirince

Uygulama açık kalabilir. Kapatmak için komut penceresine şunu yazın:

```
docker compose stop
```

Kayıtlar silinmez, `docker compose up -d` ile kaldığı yerden açılır. Test 1'deki anahtarlık ve ilanı listelerde kalır,
çünkü teslim edilen eşyanın kaydı silinmez. Testi istediğiniz kadar tekrarlayabilirsiniz.

## Sonuç tablosu

Testi yapan: ____________________  Tarih: ____________

| Ne denendi | Geçti | Kaldı | Not |
|---|:---:|:---:|---|
| Uygulama açıldı, görevli girişi yapıldı | ☐ | ☐ | |
| Test 1: ilan verildi, eşya kaydedilince aday çıktı | ☐ | ☐ | |
| Test 1: onaydan önce ilan sahibi eşyayı görmedi | ☐ | ☐ | |
| Test 1: e-posta geldi, teslim kodu üç yerde de aynı | ☐ | ☐ | |
| Test 1: eşya teslim edildi | ☐ | ☐ | |
| Test 2: kısa tarif kabul edilmedi, ayrıntılı tarifle iki aday çıktı | ☐ | ☐ | |
| Test 2: iki benzer kartlıktan doğrusu seçildi | ☐ | ☐ | |
| Test 2: karar geri alındı, ikinci e-posta geldi | ☐ | ☐ | |
| Test 2: ilan sahibi ilanını kapatıp sildi | ☐ | ☐ | |
| Test 3: aday çıkmayan şemsiye elle eşleştirildi | ☐ | ☐ | |
| Test 3: görevli ilanı kapatıp sildi | ☐ | ☐ | |
| Test 4: beş hatalı kullanım da engellendi | ☐ | ☐ | |

## Sorun çıkarsa

| Gördüğünüz | Ne yapmalı |
|---|---|
| `failed to connect to the docker API` | Docker Desktop kapalı. Açın, **Engine running** yazınca komutu yeniden çalıştırın |
| `no configuration file provided` | Komut penceresi yanlış klasörde. Kapatın, proje klasöründen yeniden açın (1. bölüm, 3. adım) |
| `ports are not available` ya da `port is already allocated` | 8000 numaralı portu başka bir program kullanıyor. O programı kapatın ya da bilgisayarı yeniden başlatın |
| Sayfa açılmıyor | Yarım dakika bekleyip **F5**'e basın. Komut penceresine `docker compose ps` yazın, `healthy` görünmeli |
| "Depodaki eşyalarla karşılaştırma birazdan yapılacak." | Uygulama yeni açılmış, yapay zekâ hazırlanıyor. Hazır olunca karşılaştırma kendiliğinden yapılır, bir dakika bekleyin |
| Eşleşmeler sayfasında aday çıkmıyor | 10 saniye daha bekleyip **F5**'e basın. Değişmezse ilandaki en erken tarihe bakın, eşyanın bulunma tarihinden sonra olmamalı |
| Eşya depoda ama yeni ilana aday olmuyor | Başka bir ilanla eşleştirilmiş olabilir. **Eşleşmeler** sayfasının altındaki **Teslim bekleyenler**'e bakın. Oradaki eşya yeni ilanlara ancak **Geri al** denince aday olur |
| E-posta gelmiyor | Spam klasörüne bakın. Görevli ekranında "E-posta gönderilemedi." yazıyorsa **Yeniden gönder**'e basın; ilan sahibi, eşyanın bulunduğunu e-posta gidince görür |
| "Çok fazla hatalı deneme yapıldı." | 15 dakika bekleyip yeniden deneyin |
| 2. pencere kapandı | Yeni bir gizli pencere açıp yeniden görevli girişi yapın |

Hata bulursanız hangi adımda olduğunu yazın, **Windows + Shift + S** ile ekran görüntüsü alın ve şu komutun çıktısını
ekleyin:

```
docker compose logs app --tail 50
```
