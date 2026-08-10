# SesAtlas gelistirme rehberi

## Branch akisi

- `main` kararlı branch'tir. Yalnızca pull request ve squash merge ile güncellenir.
- `dev` ortak entegrasyon branch'idir ve doğrudan push kabul eder.
- İsteğe bağlı çalışma branch'leri için `feature/`, `fix/` ve `hotfix/` önekleri kullanılır.
- `main` hedefli pull request herhangi bir branch'ten açılabilir.

`dev` üzerinde çalışmaya başlamadan önce güncel remote değişikliklerini alın:

```bash
git switch dev
git pull --rebase origin dev
```

Küçük, tek amaçlı ve açıklayıcı commitler oluşturun. Force push kullanmayın.

## Yerel kalite kontrolü

Geliştirme bağımlılıklarını kurun ve push öncesinde kalite kapısını çalıştırın:

```bash
python -m pip install -c constraints/compatible.txt -e ".[dev]"
make quality
```

Windows üzerinde `make` yoksa eşdeğer komutlar şunlardır:

```powershell
python -m pytest tests/unit
python -m ruff check .
python -m mypy src
```

Unit testler ağ erişimi, gerçek model ağırlığı veya kalıcı kullanıcı verisi gerektirmemelidir.
Gerçek model ve bileşenler arası senaryolar `tests/integration` altında tutulur.

## Pull request ve merge

`main` hedefli pull request için:

1. Unit test, Ruff ve mypy kontrollerinin tamamı geçmelidir.
2. En az bir ekip üyesi onay vermelidir.
3. Açık review konuşmaları çözülmelidir.
4. Branch, güncel `main` ile uyumlu olmalıdır.
5. Merge işlemi squash yöntemiyle yapılmalıdır.

Yeni bir commit gönderildiğinde önceki onay geçersiz sayılır ve tekrar inceleme gerekir.
