# lean-code — Tasarım Dokümanı

> Claude Code, Codex ve Antigravity için **dilden bağımsız** bir agent skill'i.
> Amaç: AI'ın yazdığı kodu **daha kısa ve tekrarsız** hale getirmek; bunu yaparken **toplam token kullanımını artırmamak, mümkünse azaltmak.**

| | |
|---|---|
| Sürüm | v1.0 (dört ölçüm turundan sonra) |
| Kapsam | Her proje, her programlama dili |
| Hedef araçlar | Claude Code, Codex, Antigravity (açık `SKILL.md` standardı) |
| Bağımlılık | Python 3.10+ (stdlib). İsteğe bağlı: `universal-ctags` |

---

## 0. Ölçümden sonraki durum (2026-12-31)

> Bu bölüm geçerli tasarımdır. Aşağıdaki bölümler ilk taslaktır; çelişki olursa bu bölüm esas alınır.

**Temel fikir:** Yapay zekâ projene uyan, kısa ve tekrarsız kod yazar; iş bitince bekçi token harcamadan kontrol eder.

Ürün iki parçadır: en çok beş maddelik **kurallar** (içinde `find` komutu) ve **bekçi** (Stop hook; Claude Code ve Codex).

**Bekçi** iş bitince yalnız son kontrolden beri değişen dosyalara bakar. Ajanın kendi commit ettiği iş, silinen ve geri alınan
dosya da buna girer; çekilen (`pull`) iş girmez. Her oturum neyin denetlendiğini kendisi tutar: `.git/lean-code/<oturum>.json`.
Sıra: önce test, sonra kopya ve ölü fonksiyon. Böylece indeksteki bir sorun test sonucunu gizlemez.

| Parça | Ne yapar | Kanıt |
|---|---|---|
| Test | Kullanıcının onayladığı komutu çalıştırır; ajana yalnız hata satırları gider | 105 oturumun 28'i son değişiklikten sonra test etmeden bitti |
| Kopya | `SAME` ve başka dosyadan birebir `DUP` | AI commit'lerinin %6'sında konuşur |
| Ölü fonksiyon | `UNUSED`: değişiklik son kullanımı sildi, fonksiyon kaldı | 30 bulgunun 28'i doğru |
| Özet | Kullanıcıya tek satır; modele gitmez | sahte modelle uçtan uca denendi |

- Ajan her sorunu bir kez duyar, bir turda en çok üç kez geri gönderilir. Temizse 0 token.
- Hook izin sormadan çalışır. Bu yüzden test komutu yalnız `.git/config` içinden okunur (`git config lean-code.test "npm test"`);
  klonlanan bir repo kendi komutunu getiremez. Onay komut içindir: komutun başlattığı kod sonradan değişirse yine sormadan çalışır.
- Projede test varsa ve komut yoksa bekçi ajana bir kez söyler: ajan komutu önerir, kullanıcı araç izniyle onaylar ya da
  reddeder. Soru proje başına bir kez gelir (`lean-code.asked`). Git komutlarına genel izin veren kullanıcıda soru çıkmaz.
- Hook Python'u `-I` ile başlatır: projedeki `json.py` gibi bir dosya, Python'un kendi modülünün yerine çalışamaz.
- `.html` sayfalarında yalnız `<script>` içindeki JavaScript okunur; sayfanın geri kalanı fonksiyon için kullanım sayılır.
- Test 120 saniyeyi geçerse durdurulur ve komut değişene kadar kapalı kalır.

**ponytail varken neden lean-code?** ponytail yazmadan önce öğüt verir, incelemesi istenince çalışır. lean-code'un kontrolü
kendiliğinden ve ajan hâlâ oturumdayken gelir.

| Kriter (bölüm 8) | Hedef | Ölçülen | Sonuç |
|---|---|---|---|
| Eklenen kod satırı | −%20 | −%39 [−49, −29] | ✅ |
| Var olanı yeniden kullanma | ≥ %80 | 9/12 (%75) | ❌ az farkla; skill'siz 6/12 |
| Doğruluk | hepsi | 17/18 | ❌ `rs5`: yüzde iki basamaklı yazıldı, gizli test tek basamak bekliyor; skill'siz de 17/18 |
| Yanlış alarm | ≤ %20 | `SAME` %17, `DUP` %8 | ✅ |
| Toplam token | artmamalı | −%5 [−27, +24], maliyet %0 [−19, +23] | ✅ artmadı; tasarruf kanıtlı değil |
| `find` isabeti | ≥ %80 | %60 | ❌ anlam değil kelime arıyor |

**Sıfırdan proje (tur 4, Haiku ve Sonnet, 16 oturum):** dört kurulum da gizli testlerin hepsini geçti. Kod satırı skill'siz
hâle göre lean-code −%28, ponytail −%22, ikisi birlikte −%19; lean-code dört karşılaştırmanın dördünde en kısaydı. Token farkı
projeye göre −%43 ile +%55 arasında, tasarruf kanıtlı değil. İkisini birlikte kurmanın faydası görülmedi.
Çıkan eksikler giderildi, **etkisi henüz ölçülmedi**: boş projede test yazılmıyordu (0/4), boş liste mesajı gibi küçük
kolaylıklar atlanıyordu, bekçi `index.html` içindeki JavaScript'i görmüyordu.

**Çıkarılanlar:** `SIMILAR` (%74 yanlış alarm), `lizard` / CCN, karmaşıklık kapısı ve `references/` (hiç işe yaramadı),
döngü denetimi (%73 yanlış alarm) ve döngü kuralı (iki görev onsuz da doğru çözüldü), `impact`.
**Açık soru:** eklentide `find` 18 oturumun 7'sinde çağrıldı (kurallar `CLAUDE.md` içindeyken 18/18). Kuralların hook ile gelmesi
ya da cümlenin yeri neden olabilir; sıradaki ölçümün konusu.
**Bekçide denenip bırakılanlar:** yazarken isimle ipucu (22 kaçan durumun 2'sinde doğru), unutulan ikiz fonksiyon (24 bulgu, 4
doğru), birlikte değişen dosyalar, yeni ama kullanılmayan fonksiyon (istenen fonksiyonu da raporlar).
**Denenip bırakılan fikir:** bitmiş projeyi kısaltma modu. On projede kopya ve kullanılmayan kod çoğunlukla satırların %1–3'ü;
gerisi çalışan kodu yeniden yazmayı ister.
**Kanıtlanmayan:** son iki kural değişikliği ve yeni bekçinin gerçek oturumdaki faydası (yalnız geçmiş commit'lerde ölçüldü).
**Ayrı skill olacak:** mimari ve tasarım. Ayrıntılar: `bench/results/ab.md`, `bench/results/offline.md`.

---

## 1. Problem

AI ile yazılan kodun gereksiz uzun olmasının başlıca sebepleri:

| # | Sebep | Etkisi | Bu skill'deki çözüm |
|---|---|---|---|
| 1 | **Projeyi görmüyor** | Mevcut fonksiyonu baştan yazıyor (tekrar kod) | Sembol indeksi + `find` |
| 2 | **Aşırı savunmacı yazıyor** | Gereksiz null/try/validasyon | Kural: sadece sınırlarda doğrula |
| 3 | **Tek geçişte yazıyor, refactor etmiyor** | Tekrarlayan bloklar fonksiyona çıkarılmıyor | Klon tespiti (`check`) |
| 4 | **Uzun cevap eğilimi** | Gereksiz yorum, açıklama metni | Çıktı kuralları |
| 5 | **Algoritma seçimi düşünülmüyor** | O(n²) döngüler, yanlış veri yapısı | Karmaşıklık kapısı |

**Önemli ayrım:** Uzun kod ≠ yavaş kod. Satır sayısı okunabilirliği ve bakımı etkiler. Performansı ise algoritma ve veri yapısı seçimi belirler. Skill iki konuyu ayrı ayrı ele alır.

---

## 2. Tasarım İlkeleri

1. **Baştan doğru yazdır, sonradan yeniden yazdırma.** "Yaz → baştan yeniden yaz" döngüsü token'ı ikiye katlar. Skill kontrolleri yazmadan **önce** yapar. Sonrasında sadece raporlanan sorunlar düzeltilir.
2. **Okuma maliyetini düşür.** En büyük token tüketimi modelin dosyaları tekrar tekrar okumasıdır. İndeks sorgusu, dosya okumanın yerini alır.
3. **Çıktı her zaman sınırlı.** Script'ler proje büyüklüğünden bağımsız olarak en fazla *k* satır döndürür. Sorun yoksa hiçbir şey yazmaz.
4. **Artımlı (incremental) çalışma.** Hiçbir işlem her seferinde tüm projeyi baştan taramaz. Sadece değişen dosyalar işlenir.
5. **Dilden bağımsızlık.** Dil bilgisi hazır araçlardan (ctags, tree-sitter) gelir. Bunlar yoksa genel bir yedek (fallback) devreye girer.
6. **Okunabilirlik > kısalık.** Hedef "en kısa kod" değil, "gereksizi olmayan kod". Mantığı gizleyen zekice tek satırlıklar yasaktır.
7. **Tur sayısını en aza indir.** Ajanlarda her ekstra CLI çağrısı yeni bir API turu, yani ek gecikme ve maliyet demektir. Script'ler sadece faydası maliyetinden büyük olduğunda çağrılır (bkz. 6.1 "When to run what" tablosu). Birden fazla sorgu tek çağrıda yapılır.

---

## 3. Mimari

```
lean-code/
├── SKILL.md                      # Kısa iş akışı (tetiklenince yüklenir)
├── scripts/
│   ├── lean.py                   # CLI: install | index | find | check | impact
│   └── extract.py                # ctags / tree-sitter / regex çıkarıcılar
└── references/                   # Sadece gerektiğinde okunur
    ├── complexity-patterns.md    # Verimsiz kalıp → verimli karşılık tablosu
    └── checklist.md              # Araç yoksa elle uygulanacak kontrol listesi
```

Projede oluşan veri (git'e eklenmez):

```
<proje>/.lean-code/
└── index.db                      # SQLite: dosyalar, semboller, token'lar, parmak izleri
```

### Katmanlar

| Katman | Ne zaman yüklenir | Yaklaşık maliyet |
|---|---|---|
| `AGENTS.md` / `CLAUDE.md` kuralları | Oturum boyunca bağlamda, her istekte input | ~100 token |
| Skill açıklaması (`description`) | Her oturumda, skill listesinde | ~50 token |
| `SKILL.md` gövdesi | Skill tetiklenince, bir kez (küçük düzeltmelerde tetiklenmez, bkz. 6.1) | ≤ 800 token (hedef) |
| `references/*.md` | Sadece gerekirse | 300–600 token |
| `find` çıktısı | Çağrı başına | Grup başına ≤ 8 satır, toplam ≤ 25 satır (~400 token üst sınır) |
| `check` çıktısı | Çağrı başına | Sadece ihlaller; sorun yoksa 0 |

**Tek doğruluk kaynağı:** Kuralların tek kaynağı `SKILL.md`'dir. `AGENTS.md` / `CLAUDE.md` eki elle yazılmaz, `lean.py install` tarafından `SKILL.md`'deki işaretli kurallardan üretilir. Böylece iki dosya zamanla birbirinden kopmaz (drift).

> **Not:** `SKILL.md` ve kurallar **İngilizce** yazılır. Türkçe metin çoğu tokenizer'da aynı anlam için genellikle daha fazla token tutar. Bu doküman Türkçedir, skill dosyaları İngilizcedir.

---

## 4. Algoritmalar

Notasyon: **F** = dosya sayısı, **B** = toplam byte, **Δ** = değişen dosyalar, **S** = sembol sayısı, **T** = token sayısı, **k** = çıktı limiti.

### 4.1 Artımlı Sembol İndeksi (`lean.py index`)

**Amaç:** Projedeki tüm fonksiyon, metot ve sınıf tanımlarını isim, imza ve konumlarıyla tutmak.

**Dosya keşfi**
- Git deposuysa: `git ls-files` → `.gitignore`'a uyar, çok hızlıdır.
- Değilse: dizin taraması. `node_modules`, `.venv`, `build`, `dist`, `.git`, `target`, `bin`, `obj` atlanır.

**Değişiklik tespiti** (iki aşamalı, ucuzdan pahalıya)
1. `stat()` → `(mtime_ns, size)` kayıtla aynıysa dosya **atlanır**. Okuma yapılmaz.
2. Farklıysa içerik hash'i (`blake2b`) hesaplanır. Hash aynıysa sadece mtime güncellenir (ör. `touch`, checkout).
3. Hash farklıysa dosya "değişti" listesine girer.

> **Git optimizasyonu:** Son indekslenen `HEAD` commit'i saklanır. Değişen dosyalar git'ten alınır. Böylece O(F) stat yerine O(Δ) maliyet oluşur. Büyük monorepo'larda fark ciddidir.
>
> ```
> git cat-file -e <eski>^{commit}                       # eski commit hâlâ var mı?
> git diff --name-status --no-renames <eski> HEAD       # commit'ler arası değişim
> git status --porcelain --untracked-files=all --no-renames   # commit edilmemiş + yeni dosyalar
> ```
>
> **Sınır durumları:**
> - **Rebase, amend, branch değişimi:** `git diff A B` iki ağacı doğrudan karşılaştırır, A'nın HEAD'in atası olması gerekmez. Bu yüzden bu durumlar tek başına sorun değildir.
> - **Eski commit silinmiş** (`gc`, shallow clone): `cat-file -e` başarısız olur → güvenli yola, yani tam stat taramasına düşülür.
> - **Rename/taşıma:** `--no-renames` ile "eski yolu sil + yeni yolu ekle" olarak işlenir. Eski yolda bayat kayıt kalmaz.
> - **Untracked dosyalar:** `--untracked-files=all` olmadan git yeni klasörleri tek satırda özetler ve içindeki dosyalar kaçar.
> - **Submodule'lar:** İndekslenmez. Ayrı bir repo olarak ele alınır.
> - **Git hata verirse** (repo bozuk, git yok): Sessizce devam edilmez, stat taramasına düşülür.

**Sembol çıkarma** (öncelik sırasıyla)
1. **universal-ctags:** Değişen dosya listesi **tek bir süreçle** verilir (`ctags -L - --fields=+nS ...`). Dosya başına ayrı süreç açılmaz, çünkü süreç başlatma maliyeti dosya sayısıyla çarpılır.
2. **tree-sitter** (kuruluysa): Daha doğru imza ve çağrı bilgisi verir (bkz. 4.4).
3. **Regex yedeği:** Yaygın dil aileleri için önceden derlenmiş kalıplar (`def`, `function`, `func`, `fn`, `=>`, C-benzeri imzalar). Dosya başına tek doğrusal geçiş yapılır. Doğruluğu daha düşüktür ama hiçbir şey kurulu olmadan çalışır.

**Çıkarıcı güvenilirliği ve yedeğe düşme**
- Üç çıkarıcı farklı kalitede sonuç verir. Regex yedeği çok satırlı imzaları, generic tipleri, dekoratörleri ve anonim fonksiyonları kaçırabilir. ctags'in çıktısı da dile ve parser sürümüne göre değişir.
- Her sembol için kaynağı saklanır: `source ∈ {ctags, treesitter, regex}`.
- Yedeğe düşme **dosya bazında** yapılır. ctags bir dosyada hata verir veya hiç sembol döndürmezse sadece o dosya regex'e düşer. Sessizce bozuk kayıt yazılmaz, dosya ya geçerli sonuçla ya da hiç indekslenmez.
- `find` çıktısında regex kaynaklı satırlar `~` ile işaretlenir: model bunun düşük güvenilirlikli bir ipucu olduğunu bilir.
- Hangi dilde hangi çıkarıcının yeterli olduğu tahminle değil, bölüm 8'de dil bazında ölçülerek belirlenir.

**Saklama:** SQLite (Python stdlib, her platformda var)

```sql
PRAGMA journal_mode = WAL;      -- okuyucular yazıcıyı beklemez
PRAGMA busy_timeout = 5000;     -- kilitte hata yerine 5 sn bekle

files   (path TEXT PRIMARY KEY, mtime_ns INT, size INT, hash BLOB)
symbols (id INTEGER PRIMARY KEY, path TEXT, line INT, kind TEXT, name TEXT,
         signature TEXT, source TEXT)
tokens  (token TEXT, symbol_id INT)          -- ters indeks
CREATE INDEX ix_sym_path ON symbols(path);
CREATE INDEX ix_tok      ON tokens(token);
```

> **Eşzamanlılık:** Claude Code'da alt ajanlar (subagent) aynı anda `find` çalıştırabilir. WAL modu sayesinde okumalar yazmayı beklemez. İki süreç aynı anda indeks güncellemeye çalışırsa `busy_timeout` ikincisini bekletir, "database is locked" hatası oluşmaz.

**İsim token'lama:** `parseDateString` → `parse, date, string`. `user_id` → `user, id`. `HTTPServer` → `http, server`. camelCase, snake_case, kebab-case ve kısaltmalar ayrılır, hepsi küçük harfe çevrilir.

**Ek token kaynakları (isabet oranı için):** Sadece fonksiyon adı değil, şunlar da aynı ters indekse eklenir:
- Dosya yolu parçaları: `src/utils/time/convert.ts` → `utils, time, convert`
- Docstring'in veya fonksiyonun üstündeki yorumun ilk satırı (varsa)

Böylece `convertTimestamp`, `"date"` aramasında bile `time/` klasöründe olduğu veya docstring'inde "date" geçtiği için bulunabilir. Maliyeti indeks boyutunda küçük bir artıştır, sorgu karmaşıklığı değişmez.

**Güncelleme:** Silinen ve değişen dosyaların sembolleri `path` indeksi üzerinden silinir. Yenileri **tek bir transaction** içinde eklenir. Satır başına commit yapılmaz, çünkü her commit ayrı bir disk senkronizasyonu demektir.

```
index(root):
    files   ← list_files(root)                       # O(F)  veya git ile O(Δ)
    removed ← known_paths − files
    changed ← [f ∈ files | stat_or_hash_differs(f)]   # okuma sadece aday dosyalarda
    BEGIN
        DELETE symbols, tokens WHERE path ∈ removed ∪ changed
        INSERT extract(changed)                       # tek ctags çağrısı
    COMMIT
```

### 4.2 Sorgu (`lean.py find "<anahtar kelimeler>"`)

**Amaç:** Model yeni kod yazmadan önce "bu iş için zaten bir fonksiyon var mı?" sorusunu birkaç yüz token'a cevaplayabilsin.

1. Önce artımlı `index` çalışır. Değişiklik yoksa maliyet sadece değişiklik kontrolüdür.
2. Sorgu aynı kurallarla token'lara ayrılır: `"parse date"` → `{parse, date}`.
3. Ters indeksten aday semboller toplanır. Ön ek (prefix) eşleşmesi aralık taramasıyla yapılır: `token >= 'pars' AND token < 'part'`. Ön ek araması **en az 4 karakterli** terimlerde yapılır. `"con"` gibi kısa bir ön ek `config, connect, console, convert…` gibi binlerce sembole eşleşip posting listesini patlatır.
4. Puan = eşleşen token sayısı. Eşitlikte kısa isim öne geçer.
5. Grup başına en iyi **8** sonuç, tüm gruplar için toplam en fazla **25 satır** döndürülür. 8 sayısı bir başlangıç değeri. Daha düşük bir limit (ör. 5) token kazandırır ama eşanlamlı kelimeyle yapılan aramalarda doğru sonucu listenin dışına itebilir. Doğru değer bölüm 8'de isabet/token dengesine bakılarak seçilir.

**İndeks güncelleme gecikmesi:** `find` içindeki güncelleme değişiklik yoksa ucuzdur: sadece `git status`. Ağır durum branch değiştirdikten sonra oluşur, ama orada güncelleme doğruluk için zaten gereklidir. Güncellemeyi arka plana atmak bilerek reddedildi: model eski indeksten yanlış "yok" cevabı alabilir, ayrıca ajan kabuklarında arka plan süreçleri öldürülebilir. Bunun yerine güncelleme 1 saniyeyi aşarsa çıktının ilk satırında süre raporlanır (`index: 412 dosya, 1.8 sn`). Böylece sorun varsa ölçümlerde görünür.

**Sözcüksel arama körlüğü ve önlemi:** Ters indeks anlamı değil kelimeyi eşleştirir. `"parse date"` araması, `convertTimestamp` fonksiyonunu kaçırabilir. Önlemler:
- **Model tarafı:** `SKILL.md` modele tek ifade yerine **3–5 eşanlamlı veya kök kelimeyle** arama yaptırır: `"parse date time timestamp convert"`. Puanlama "en çok eşleşen önce" olduğu için fazladan kelime gürültü yaratmaz, sadece isabeti artırır. Eşanlamlıyı bulmak modelin güçlü olduğu bir iş, bu yüzden sözlük gömülmez.
- **Tek tur:** Birden fazla ihtiyaç tek çağrıda sorgulanır: `lean.py find "parse date time timestamp" "format money currency price"`. Her grup için ayrı top-8 döner, toplam 25 satır sınırı geçerlidir.
- **İleri sürüm (isteğe bağlı):** Embedding tabanlı anlamsal arama. Dış bağımlılık ve ek maliyet getirdiği için v0.x kapsamında değil.

```sql
SELECT s.path, s.line, s.signature, s.source, COUNT(*) AS score
FROM tokens t JOIN symbols s ON s.id = t.symbol_id
WHERE t.token IN (?, ?, ...)
GROUP BY s.id
ORDER BY score DESC, LENGTH(s.name) ASC
LIMIT 8;
```

**Çıktı formatı** (satır başına ~12–20 token; `kind` sütunu imzadan anlaşıldığı için kaldırıldı):

```
# parse date time timestamp
src/utils/date.py:42 parse_date(text: str, fmt: str = ISO) -> date
src/api/handlers.ts:118 parseDateParam(req: Request): Date | null
~ scripts/legacy/conv.js:9 toDate(s)
```

### 4.3 Klon Tespiti (`lean.py check <dosyalar>`)

**Amaç:** Yeni yazılan kodun projede zaten var olan kodu veya fonksiyonu tekrar edip etmediğini tespit etmek. Bu kontrol **sadece değişen dosyalar** üzerinde yapılır. İki ayrı kontrolden oluşur:

#### a) Yeni sembol benzerliği (`SIMILAR`)

Model `find`'ı atlasa veya yanlış kelimelerle arasa bile mükerrer fonksiyonu yakalayan **deterministik güvenlik ağıdır**:

1. İndeks güncellenirken değişen dosyalarda **yeni eklenen semboller** bulunur: eski ve yeni sembol kümesinin farkı alınır.
2. Her yeni sembolün isim, yol ve docstring token'larıyla, 4.2'deki sorgu (kendisi hariç) çalıştırılır.
3. Skoru eşiğin üzerindeyse (ör. isim token'larının ≥ %60'ı eşleşiyorsa) raporlanır: `SIMILAR  formatDate (src/ui/x.ts:12) ≈ format_date (src/utils/date.py:30)`.

Maliyeti O(yeni sembol × P_q)'dur. Yeni sembol sayısı genelde 1–5 olduğundan pratikte sabittir. Sınırı: sadece sözcüksel benzerliği yakalar. Tamamen farklı isimli mükerrer bir fonksiyonu bulamaz, o durumu `find`'daki eşanlamlı arama karşılar.

#### b) Kod klonu (`DUP`) — Winnowing

**Yöntem:** *Winnowing* parmak izi algoritması (intihal tespit araçlarında kullanılan teknik).

1. **Genel lexer:** Kod; tanımlayıcı, sayı, string ve operatör token'larına ayrılır. Yaygın yorum sözdizimleri (`//`, `#`, `--`, `/* */`) atılır.
2. **İki seviyeli normalizasyon:** Sayılar `NUM`, string'ler `STR` olur. Tanımlayıcılar için iki ayrı parmak izi kümesi tutulur:
   - **Birebir (varsayılan):** Tanımlayıcı isimleri **korunur**. Sadece gerçekten kopyalanmış kodu yakalar. Eşik ≥ 39 token.
   - **Yapısal:** Küçük bir evrensel anahtar kelime kümesi (`if, for, while, return, class, try, …`) dışındaki tüm tanımlayıcılar `ID` olur. Değişken adı değiştirilmiş kopyaları yakalar, ama iki farklı CRUD endpoint'i veya iki farklı form doğrulayıcı gibi aynı kalıba uyan farklı mantıkları da eşleştirebilir. Bu yüzden sadece **uzun eşleşmelerde (≥ 78 token)** raporlanır.

   Yapısal küme ek alan tutar (parmak izi sayısı ~2 katı). Karşılığında yanlış pozitiflerin en büyük kaynağı kapanır.
3. **Boilerplate eleme (hash'ten önce):** Şunlar token akışından çıkarılır:
   - `import` / `using` / `require` / `include` / `package` / `namespace` satırları
   - Sadece tip tanımı olan bloklar: `interface`, `type` alias, `struct`/`record` alan listeleri, C# property listeleri
   - Üretilmiş dosyalar: `*.g.cs`, `*.Designer.cs`, `*.d.ts`, `*.min.js`, migration'lar, lock dosyaları

   > **Bilinçli ödünleşim:** Tip tanımlarını elemek, birebir kopyalanmış DTO/model sınıflarını da görünmez yapar. Bunun karşılığında şablon kodu bol dillerde yanlış alarm ciddi oranda azalır. Bu kopyalar klon tespitiyle değil isimle yakalanır: büyük değişikliklerde `find` ile önceden, her durumda SIMILAR ile sonradan. Ölçümler kaçan DTO kopyalarının önemli olduğunu gösterirse tip blokları ayrı ve daha yüksek bir eşikle tekrar dahil edilir.
4. **k-gram hash'leri:** Ardışık *k* token'ın kayan (rolling) hash'i alınır. Her adım O(1) maliyetlidir.
5. **Winnowing:** Her *w* genişliğindeki pencereden en küçük hash seçilir ve konumuyla saklanır.
   - **Garanti:** *w + k − 1* token'dan uzun her ortak parça mutlaka yakalanır. *k*'dan kısa eşleşmeler ise hiç raporlanmaz.
   - Başlangıç ayarı: *k* = 20, *w* = 20, yani ≥ 39 token'lık (~6–8 satır) kopyalar. TypeScript, C# ve React gibi şablon kodu bol dillerde yanlış alarmı azaltmak için eşik bilerek yüksek tutuldu. Ölçümle (bölüm 8) aşağı çekilebilir.
6. **Frekans filtresi (veriye dayalı boilerplate tespiti):** Bir parmak izi projede **≥ 5 farklı dosyada** geçiyorsa kalıp olma ihtimali yüksektir (ör. React bileşen iskeleti, controller şablonu). Ama aynı helper'ın 7 dosyaya kopyalanması da tam olarak böyle görünür ve projedeki en kötü tekrar budur. Bu yüzden iz tamamen yok sayılmaz, eşleşme uzunluğuna göre ayrılır:
   - **Kısa eşleşme** (< 2 × eşik, yani < 78 token): Kalıp kabul edilir ve yok sayılır.
   - **Uzun eşleşme** (≥ 78 token): Tek satırlık bir özet olarak raporlanır: `PATTERN  <ilk konum>  ≈ 7 dosyada`. Her dosya ayrı ayrı listelenmez, böylece çıktı O(1) satırda kalır.

   Her hash için dosya sayacı tutulduğundan kontrolü O(1)'dir.
7. Parmak izleri `fingerprints(hash, path, line)` tablosunda tutulur ve indeksle birlikte artımlı güncellenir.
8. `check`, değişen dosyaların parmak izlerini tabloda arar. Aynı fonksiyon içinde ardışık eşleşmeler birleştirilir ve **sadece ihlaller** yazdırılır.

> **DUP bir ipucudur, emir değil.** Model her DUP raporunda soyutlama yaparsa aşırı soyutlama (over-abstraction) oluşur. `SKILL.md` modele sadece iki kod **aynı anlamı** taşıyorsa ve **3+ tekrar kuralı** sağlanıyorsa fonksiyona çıkarmasını, aksi halde DUP'u yok saymasını söyler.

**İsteğe bağlı fonksiyon metrikleri:** `lizard` kuruluysa çok sayıda dil için çalışır:

```
lizard -C 10 -L 60 -a 5 -w <değişen dosyalar>
```

Bu komut sadece eşik aşan fonksiyonları yazdırır: döngüsel karmaşıklık > 10, uzunluk > 60 satır, parametre sayısı > 5.

**Örnek çıktı:**

```
SIMILAR  formatDate (src/ui/table.ts:12) ≈ format_date (src/utils/date.py:30)
DUP      src/api/orders.ts:88-101 ≈ src/api/invoices.ts:40-53 (46 token, birebir)
CCN      src/core/pricing.py:compute_total ccn=14 (limit 10)
```

**Harici araçlar güvenli çağrılır:** `lizard`, `ctags`, `tree-sitter` her çağrıdan önce `shutil.which` / import kontrolüyle aranır ve `try/except` ile sarılır. Eksik veya uyumsuz sürümde script çökmez. O kontrol atlanır ve çıktıya tek satırlık bir not düşülür (`note: lizard not found, CCN skipped`).

Sorun yoksa çıktı boştur ve token harcanmaz.

### 4.4 Etki Analizi — v2 (`lean.py impact <sembol>`)

tree-sitter ile çağrı kenarları çıkarılır: `edges(caller_id, callee_name)`. Bir sembol değiştirildiğinde onu çağıranlar, **derinlik ≤ 2** ile ters yönde BFS yapılarak bulunur ve çıktı *k* satırla sınırlanır.

> İsim tabanlı eşleşme yaklaşık sonuç verir (aynı isimli farklı fonksiyonlar karışabilir). Bu bir "nereye bakmalıyım" ipucudur, kesin bir derleyici analizi değildir.

### 4.5 Karmaşıklık Özeti

| İşlem | Zaman | Not |
|---|---|---|
| İlk indeks | O(B) | Tüm dosyalar bir kez okunur |
| Artımlı indeks | O(F) stat + O(B_Δ) | Git ile O(Δ) + O(B_Δ) |
| `find` | O(log T + P_q + c·log c) | P_q: sorgu token'larının posting listeleri, c: aday sayısı |
| `check` — SIMILAR | O(n_yeni · P_q) | n_yeni: yeni eklenen sembol sayısı (genelde 1–5) |
| `check` — DUP | O(T_Δ) + O(T_Δ / w) sorgu | Sadece değişen kod işlenir, iki parmak izi kümesi |
| `impact` | O(V′ + E′) | Derinlikle sınırlı alt graf |
| Alan | O(S + 2T / w) | Semboller + iki seviyeli parmak izleri |

Tüm çıktılar **O(k)** ile sınırlıdır. Proje 10 dosya da olsa 100.000 dosya da olsa modelin okuduğu miktar aynıdır.

---

## 5. Karmaşıklık Kapısı (üretilen kodun verimliliği)

Script'ler **kod kopyasını** ve **fonksiyon karmaşıklığını** ölçebilir. Ama bir algoritmanın O(n²) mi O(n log n) mi olduğunu her dilde genel olarak statik analizle bulmak pratik değildir. Bu yüzden bu adım modele bırakılır, ama zorunlu ve kısa bir formatla:

"Non-trivial logic" ifadesi modeller için muğlak kalıyor. Model basit bir `map` için bile not yazıp gürültü yapabiliyor. Bu yüzden tetikleyiciler **somut ve kapalı bir liste** olarak verilir. Kapı sadece yazılacak kod şunlardan birini içeriyorsa açılır:

- İç içe döngü (aynı veya farklı koleksiyonlar üzerinde)
- Döngü içinde koleksiyonda arama (`in`, `contains`, `indexOf`, `find`, `filter`)
- Sıralama, gruplama, tekilleştirme (dedup) veya birleştirme (join)
- Özyineleme (recursion)
- Döngü içinde I/O: veritabanı, API, dosya

> Bu durumlarda, yazmadan **önce** ajanın kendi planında/düşünmesinde tek satır: `DS: <veri yapısı> | Time: O(...) | Space: O(...)`. Bu satır **koda yorum olarak yazılmaz** ve kullanıcıya gösterilmez.

Tek bir `map` / `filter` / basit döngü, sabit boyutlu veri ve UI kodu kapıyı açmaz. Sınırsız boyutlu girdi üzerinde O(n log n)'den kötüyse `references/complexity-patterns.md` okunur ve daha iyi seçenek uygulanır.

> **Sınırı:** Bu adım modelin plan/düşünme aşamasına dayanır. Bu aşama araca ve modele göre gizli, özetlenmiş veya hiç olmayabilir. Yani kapının gerçekten uygulanıp uygulanmadığı doğrudan denetlenemez. Etkisi bölüm 8'de dolaylı olarak ölçülür: üretilen kodda O(n²) kalıplarının sıklığı, `complexity-patterns.md` dosyasının ne kadar okunduğu ve büyük girdiyle yapılan benchmark sonuçları.

`complexity-patterns.md` içeriği (dilden bağımsız):

| Verimsiz kalıp | Verimli karşılık |
|---|---|
| Döngü içinde listede arama (`x in list`, `indexOf`) | Set / hash map → O(n²) yerine O(n) |
| Aynı koleksiyon üzerinde iç içe döngü (eşleştirme, gruplama) | Önce hash map ile grupla |
| Sadece ilk *k* eleman için tüm listeyi sıralama | Heap / partial sort → O(n log k) |
| Döngüde string birleştirme | Builder / `join` |
| Döngüde veritabanı veya API çağrısı (N+1) | Toplu (batch) sorgu |
| Döngüde aynı değeri tekrar hesaplama | Döngü dışına al veya cache'le |
| Döngüde regex derleme | Bir kez derle |
| Sıralı veride doğrusal arama | İkili arama → O(log n) |
| Tüm dosyayı belleğe alıp tek geçişte işleme | Akış (stream) / satır satır okuma |
| Gereksiz kopyalar (`slice`, `copy`) döngüde | Yerinde işlem veya indeksle erişim |

---

## 6. Skill Dosyaları (Taslak)

### 6.1 `SKILL.md`

```markdown
---
name: lean-code
description: Use when adding a new function, class, helper, or feature to a codebase in any language. Finds existing code to reuse first, checks complexity of loops/sorting/recursion, and flags duplicated or verbose code. Not for small bug fixes, renames, config, or text edits.
---

# Lean Code

## When to run what
| Change | `find` (before) | `check` (after) |
|---|---|---|
| < ~15 lines, no new function/class/helper | skip | skip |
| < ~15 lines, adds a new function/class/helper | skip | run (catches similar existing symbols) |
| ≥ ~15 lines, no new function/class/helper | skip | run |
| ≥ ~15 lines, adds new functions/classes/helpers | run | run |
Rules in section 3 always apply.

## 1. Find before write
When the table says so, run ONE call before writing:
`python "<skill_dir>/scripts/lean.py" find "<3-5 synonyms/stems>" ["<next need>" ...]`
- Use synonyms and stems, not one phrase: "parse date time timestamp convert".
- Put every need of the task into the same call; do not call find repeatedly.
- Reuse or extend a match instead of writing a new one.
- Open only the matched files at the matched lines; do not read whole directories.

## 2. Complexity gate
Applies ONLY if the code has: nested loops, search inside a loop (in/contains/indexOf/find/filter), sort/group/dedup/join, recursion, or I/O inside a loop.
Then, in your plan (not in code comments, not in the reply), state: `DS: ... | Time: O(...) | Space: O(...)`.
If worse than O(n log n) on unbounded input, read references/complexity-patterns.md and choose the better option.
A single map/filter, fixed-size data, or UI code does not trigger the gate.

## 3. Write minimal
- Validate only at boundaries (user input, I/O, external APIs); trust internal callers and types.
- Comments explain *why*, never restate *what*.
- Extract a function when a block of 3+ lines repeats; do not create single-use abstractions.
- No unused imports, params, variables, or speculative options.
- Prefer existing project utilities and the standard library over new code or new dependencies.
- Readability beats brevity: no clever one-liners that hide logic.

## 4. Check (no rewrite pass)
When the table says so, run once at the end:
`python "<skill_dir>/scripts/lean.py" check <changed files>`. It prints only violations.
- SIMILAR: if the existing symbol does the same job, use it and delete yours.
- DUP is a hint: extract only if both blocks mean the same thing and the 3+ rule holds; otherwise ignore it.
- Fix only what it reports. Never rewrite whole files to "clean up".
- If the script cannot run, apply references/checklist.md instead.

## Output
Summarize the change in 1-3 sentences: what changed and why. Do not restate the diff line by line.

<!-- lean:rules-start  (lean.py install copies the lines below into AGENTS.md / CLAUDE.md) -->
- Adding a function/class/helper: follow the lean-code skill (`lean.py find` before, `lean.py check` after).
- Nested loops, search-in-loop, sort/group/dedup, recursion, I/O in loops: plan data structure and Big-O first.
- Validate only at boundaries; no comments restating code; no unused code; fix only what check reports.
<!-- lean:rules-end -->

> On Windows, use `py` if `python` is not found.
```

**Bu taslaktaki kararların gerekçesi:**
- **Daraltılmış `description`:** Önceki "Use when writing… code" ifadesi her kod görevinde, en küçük düzeltmede bile skill'i tetikleyip ~800 token yüklüyordu. Yeni açıklama sadece yeni fonksiyon/özellik eklemede tetiklenir ve "Not for…" ile negatif örnek verir.
- **Küçük helper için `find` yerine `check`:** 15 satırın altındaki bir değişiklikte önce `find`, sonra `check` çalıştırmak 6 satırlık bir helper için 2 tur demek. Bunun yerine sadece sonda `check` çalışır. SIMILAR, yeni sembolü indekste deterministik olarak arar. Benzer bir fonksiyon bulunursa model 6 satırı silip mevcut olanı kullanır; küçük kodu geri almak ucuzdur. Büyük değişikliklerde ise mükerrer kodu baştan yazmak pahalı olduğu için `find` önceden çalışır.
- **Tırnaklı yol:** `<skill_dir>` boşluk veya özel karakter içerirse (ör. `C:\Users\Ad Soyad\...`) tırnaksız komut kırılır.
- **Çıktı kuralı:** "Diff'i hiç açıklama" kuralı karmaşık değişikliklerde kullanıcının "bunu açıkla" diye ek bir tur açmasına yol açıyordu. Yeni kural 1–3 cümlelik özet ister, satır satır tekrarı yasaklar.

### 6.2 `AGENTS.md` / `CLAUDE.md` eki (her zaman aktif, ~80 token)

Elle yazılmaz. `lean.py install`, `SKILL.md` içindeki `lean:rules-start` / `lean:rules-end` işaretleri arasındaki satırları alıp `AGENTS.md` ve/veya `CLAUDE.md` içinde aynı işaretli bölüme yazar. Varsa üzerine yazar, yoksa ekler. `SKILL.md` güncellendiğinde `install` tekrar çalıştırılır ve iki kaynak senkron kalır.

```markdown
<!-- lean:rules-start -->
## Lean code
- Adding a function/class/helper: follow the lean-code skill (`lean.py find` before, `lean.py check` after).
- Nested loops, search-in-loop, sort/group/dedup, recursion, I/O in loops: plan data structure and Big-O first.
- Validate only at boundaries; no comments restating code; no unused code; fix only what check reports.
<!-- lean:rules-end -->
```

> Bu ekin amacı, skill'in açıklaması eşleşmediği durumlarda bile kuralların devrede kalmasıdır. Kasıtlı olarak sadece 3 satırdır: oturum boyunca bağlamda kaldığı için her satırın kalıcı bir maliyeti vardır.

---

## 7. Token Bütçesi

Tipik bir "yeni özellik ekle" görevi için **tahmini** karşılaştırma:

| Adım | Skill yok | Skill var |
|---|---|---|
| Kuralların sabit maliyeti | 0 | ~80 (çoğu araçta önbelleğe alınır) |
| Skill yükleme | 0 | ~800 (oturumda bir kez) |
| Mevcut kodu keşfetme | 3–6 dosya okuma / grep: ~3.000–10.000 | `find`: ~150–400 + 1–2 hedefli okuma: ~800 |
| Üretilen kod (output) | Referans | %20–40 daha kısa (hipotez) |
| Kontrol | 0 | 0–200 (sorun yoksa 0) |
| Yeniden yazma turu | Sık sık (kullanıcı ister) | Yok |

**Kâra geçiş noktası:** Skill, oturum başına **en az bir gereksiz dosya okumasını** veya **bir yeniden yazma turunu** önlediğinde kendini amorti eder.

**Küçük görevlerde net zarar riski:** Zaten tek seferde doğru yazılacak 10–20 satırlık bir görevde skill'in kazandıracağı bir şey yoktur, sadece maliyet ekler. Bu yüzden:
- Daraltılmış `description` sayesinde küçük düzeltmelerde skill hiç tetiklenmez. Maliyet sadece ~80 token'lık kurallar ve ~50 token'lık açıklama olur.
- Bölüm 8'deki A/B testi görevleri küçük, orta ve büyük olarak ayırır. Skill'in hangi boyutta zarar ettirdiği ayrı ayrı görülür.

### Tur (turn) ve gecikme maliyeti

Token tek maliyet değil. Ajanlarda her CLI çağrısı yeni bir API turudur: önbellek olsa bile ek gecikme ve küçük de olsa ek maliyet getirir.

| Görev tipi | Ek tur | Neden |
|---|---|---|
| Küçük düzeltme (<15 satır, yeni sembol yok) | **0** | Skill tetiklenmez / tabloya göre atlanır |
| Küçük ama yeni helper içeren değişiklik | **1** (`check`) | SIMILAR yeni sembolü sonradan kontrol eder |
| Büyük değişiklik, yeni sembol yok | **1** (`check`) | Sadece DUP / CCN |
| Yeni fonksiyon / özellik | **2** (`find` + `check`) | Tüm ihtiyaçlar tek `find` çağrısında sorgulanır |
| Büyük özellik, çok dosya | **2** | Tur sayısı dosya sayısıyla artmaz |

Kural: Ek turlar ancak bir dosya okuma turunu (veya daha fazlasını) ya da bir yeniden yazma turunu önlediğinde değerlidir.

> ⚠️ Bu tablodaki sayılar **tahmindir**. Topluluktaki benzer skill'lerin iddia edilen ve ölçülen tasarrufları arasında büyük farklar görülmüştür. Gerçek değerler bölüm 8'deki ölçümle belirlenmelidir.

---

## 8. Değerlendirme Planı

**Test seti:** 3 farklı dilde (ör. Python, TypeScript, C#) birer orta boy proje. Her projede görevler boyuta göre ayrılır: 2 küçük (<15 satır), 2 orta, 1 büyük; toplam 15 görev. Görevlerin bir kısmı bilerek projede zaten var olan bir yardımcı fonksiyonu gerektirmeli. En az bir projede şablon kodu bol bir framework (ör. React veya ASP.NET) olmalı ki klon tespitinin yanlış pozitifleri ölçülebilsin.

**A/B koşusu:** Her görev, aynı model ve aynı araçla **skill'siz** ve **skill'li** olarak çalıştırılır. Testler **en az iki model boyutuyla** tekrarlanır (ör. büyük model + küçük/hızlı model). Küçük modeller skill adımlarını atlamaya veya yanlış uygulamaya daha yatkındır ve skill'in onlarda zarar ettirip ettirmediği ayrıca görülmelidir.

| Metrik | Nasıl ölçülür | Başarı kriteri (ilk hedef) |
|---|---|---|
| Toplam token (input + output) | Aracın kullanım raporu | Skill'siz ≥ skill'li |
| Eklenen NLOC | `lizard` / `git diff --stat` | −%20 |
| Kopya oranı | `lean.py check` / `jscpd` | Azalma |
| Ort. döngüsel karmaşıklık | `lizard` | Artmamalı |
| Mevcut fonksiyonu yeniden kullanma | Elle kontrol | ≥ %80 |
| Doğruluk | Projenin testleri | Hepsi geçmeli |
| Çalışma süresi | Büyük girdiyle mikro benchmark | Gerileme yok |
| Ek tur sayısı ve gecikme | Ajan logları, `find`/`check` süreleri | Görev boyutu tablosuyla (bölüm 7) uyumlu |
| Kurala uyum | Loglarda `find`/`check` çağrılması gereken durumlarda çağrıldı mı | ≥ %80; düşükse kural değil tetikleyici gözden geçirilir |
| Gereksiz refactor | DUP sonrası yapılan soyutlamaların elle incelenmesi | DUP kaynaklı gereksiz helper: 0 |
| Karmaşıklık kapısı etkisi (dolaylı) | Çıktıda O(n²) kalıp sayısı, `complexity-patterns.md` okunma sayısı | Skill'li < skill'siz |
| Yanlış pozitif oranı | DUP / SIMILAR raporlarının elle etiketlenmesi | ≤ %20 |
| `find` isabeti | Var olan helper'ın ilk 8 sonuçta çıkma oranı | ≥ %80; limit buna göre ayarlanır |

**Sonuçlar görev boyutuna ve model boyutuna göre ayrı raporlanır.** Ortalama tek başına yanıltıcıdır: skill büyük görevlerde kazandırıp küçüklerde zarar ettirebilir.

Kriterleri sağlamayan kural veya adım **çıkarılır**. Skill, işe yaramayan her satırın token maliyetini öder. Eşik değerleri (39 / 78 token, 5 dosya, top-8, 15 satır) bu ölçümle kalibre edilir.

---

## 9. Kurulum

| Araç | Proje bazında | Kullanıcı bazında |
|---|---|---|
| Claude Code | `.claude/skills/lean-code/` | `~/.claude/skills/lean-code/` |
| Codex | `.agents/skills/lean-code/` | `~/.codex/skills/lean-code/` |
| Antigravity | `.agents/skills/lean-code/` | Sürüme göre değişiyor, resmi dokümana bakılmalı |

- Tek kaynak tutmak için skill klasörü bir kez tutulur, diğer konumlara **symlink** verilir. Windows'ta symlink yönetici izni veya geliştirici modu gerektirebilir. Olmazsa `lean.py install --copy` klasörü kopyalar.
- `lean.py install` şunları yapar: `AGENTS.md` / `CLAUDE.md` kural bölümünü üretir, `.lean-code/` klasörünü `.gitignore`'a ekler, isteğe bağlı araçların varlığını raporlar.
- İsteğe bağlı araçlar: `universal-ctags`, `pip install lizard`, `pip install tree-sitter tree-sitter-language-pack`. Hiçbiri zorunlu değildir; eksik olan atlanır (bkz. 4.3).

**Araçlar arası farklar ve duman testi:** Araçlar frontmatter alanlarını, `<skill_dir>` yol çözümlemesini, symlink takibini ve `AGENTS.md` / `CLAUDE.md` okuma sırasını birebir aynı ele almayabilir. Bu yüzden her hedef araçta en az bir uçtan uca duman testi (smoke test) yapılır:

1. Skill listede görünüyor mu ve yeni fonksiyon isteyen bir görevde tetikleniyor mu?
2. Küçük bir düzeltmede tetiklenmiyor mu?
3. `find` ve `check` komutları boşluklu bir yolda (ör. `C:\Users\Ad Soyad\…`) ve Windows'ta `py` ile çalışıyor mu?
4. `AGENTS.md` / `CLAUDE.md` bölümü okunuyor mu?

---

## 10. Riskler

| Risk | Önlem |
|---|---|
**İndeks ve algoritma**

| Risk | Önlem |
|---|---|
| İndeks eskir | Her `find` öncesi artımlı güncelleme yapılır (değişiklik yoksa çok ucuz) |
| `find` içindeki güncelleme gecikme yaratır | Tek çağrıda çoklu sorgu; 1 sn'yi aşan güncelleme çıktıda raporlanır ve ölçülür. Arka plana atma bilerek reddedildi (bayat sonuç riski) |
| Git sınır durumları (gc, rename, untracked) bayat kayıt bırakır | `cat-file -e` kontrolü, `--no-renames`, `--untracked-files=all`; git hata verirse stat taramasına düşülür |
| Çıkarıcılar arası kalite farkı, sessiz bozuk sembol | Sembol başına `source` kaydı, dosya bazında yedeğe düşme, regex sonuçları `~` ile işaretli |
| Regex yedeği yanlış sembol çıkarır | ctags / tree-sitter varsa yedek kullanılmaz; çıktı sadece ipucudur |
| Klon tespitinde yanlış pozitif | Varsayılan birebir eşleşme (isimler korunur, ≥ 39 token); yapısal eşleşme sadece ≥ 78 token; import/tip tanımı/üretilmiş dosya eleme; ≥ 5 dosyada geçen kısa izleri yok sayma |
| Frekans filtresi çok dosyaya kopyalanmış helper'ı gizler | Uzun eşleşmeler (≥ 78 token) filtreden muaf, tek satırlık `PATTERN` özetiyle raporlanır |
| Tip eleme kopyalanmış DTO'ları gizler | Yeni tipler SIMILAR ile kontrol edilir; ölçüme göre tip blokları ayrı eşikle geri alınabilir |
| Sözcüksel arama ilgili fonksiyonu kaçırır | 3–5 eşanlamlı kelimeyle sorgu, yol ve docstring token'ları; ileride embedding |
| Kısa ön ekler posting listesini patlatır | Ön ek araması en az 4 karakterli terimlerde |
| Alt ajanlar aynı anda indekse yazar | SQLite WAL modu + `busy_timeout` |
| Çok büyük repo | Git tabanlı değişiklik tespiti, çıktı limiti, SQLite indeksleri |

**Ajan davranışı**

| Risk | Önlem |
|---|---|
| Skill tetiklenmez | `AGENTS.md` / `CLAUDE.md` ekindeki kurallar her zaman aktif |
| Skill küçük düzeltmelerde gereksiz tetiklenir | Daraltılmış `description` + "Not for…" negatif örnekleri |
| `AGENTS.md` ile `SKILL.md` kuralları birbirinden kopar | Tek kaynak `SKILL.md`; ek `lean.py install` ile üretilir |
| Model küçük helper eklerken `find`'ı atlar | `check` içindeki SIMILAR, yeni sembolleri modele bağlı olmadan kontrol eder; uyum loglardan ölçülür |
| Model DUP'a bakıp aşırı soyutlama yapar | "DUP bir ipucudur" kuralı + birebir eşleşme varsayılanı; gereksiz refactor bölüm 8'de ölçülür |
| Karmaşıklık kapısı gürültü üretir | Kapalı tetikleyici listesi, not sadece planda (kodda ve cevapta değil) |
| Karmaşıklık kapısı uygulandı mı denetlenemez | Dolaylı ölçüm: O(n²) kalıp sıklığı, `complexity-patterns.md` okunma sayısı, benchmark |
| Çok kısa cevap, kullanıcı açıklama için ek tur açar | Çıktı kuralı: 1–3 cümlelik özet, satır satır tekrar yok |
| Küçük/zayıf modeller adımları atlar veya yanlış uygular | `SKILL.md` kısa ve tablolu; kritik kurallar `AGENTS.md`'de; A/B testi en az iki model boyutuyla. Claude Code'da istenirse `check` bir hook ile otomatik tetiklenebilir |
| Aşırı sıkıştırılmış, okunmaz kod | "Readability beats brevity" kuralı + `lizard` karmaşıklık eşiği |

**Maliyet, entegrasyon ve kapsam**

| Risk | Önlem |
|---|---|
| Ek CLI turları küçük görevleri yavaşlatır | Görev boyutu tablosu (6.1), tek çağrıda çoklu sorgu |
| Küçük görevlerde net token artışı | Skill küçük işlerde tetiklenmez; A/B testi boyuta göre ayrı raporlanır |
| Çıktı bütçesi aşılır | Grup başına 8, toplam 25 satır; `kind` sütunu kaldırıldı |
| Araçlar arası davranış farkı, boşluklu yollar | Tırnaklı komutlar, Windows için `py`, her araçta duman testi |
| İsteğe bağlı araç eksik veya sürüm uyumsuz | `shutil.which` + `try/except`; eksikse atlanır, tek satır not düşülür, çökme yok |
| Kapsam şişmesi (impact, hook, graphify) | v0.3 ve sonrası ancak v0.1–v0.2 ölçümleri başarı kriterlerini sağlarsa başlar |
| Kurallar zamanla şişer | Bölüm 8'deki ölçümle her kural kanıtlanmalı, yoksa silinmeli |

---

## 11. Yol Haritası

| Sürüm | İçerik |
|---|---|
| **v0.1** | `SKILL.md` + `install` (kural üretimi) + `index` / `find` (ctags + regex yedeği) + her araçta duman testi |
| **v0.2** | `check`: SIMILAR + iki seviyeli winnowing klon tespiti + isteğe bağlı `lizard` |
| ⛔ **Kapı** | **Bölüm 8 ölçümleri.** v0.1–v0.2 başarı kriterlerini sağlamıyorsa yeni özellik eklenmez; önce mevcut kurallar ve eşikler düzeltilir veya silinir. |
| **v1.0** | Ölçümlerle doğrulanmış kural seti, paylaşılabilir paket. Koşul: son kural metni ölçülür ve maliyet skill'siz hâli geçmez. 2026-12-30'da sağlandı: %0 [−19, +23]. **İki kural 2026-12-31'de değişti, yeni metin henüz ölçülmedi.** |

> tree-sitter, `impact` ve git hook ile indeks güncelleme plandan çıkarıldı: hiçbir ölçüm bunlara ihtiyaç göstermedi.
