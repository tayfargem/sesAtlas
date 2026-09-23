## Özet

<!-- Ne değişti ve neden? -->

Closes #

## Nasıl test edilir

<!-- Reviewer'ın tekrar üretebileceği adımlar veya komut. -->

## Test kanıtı

- [ ] `make test` (unit + deterministic API/pipeline/benchmark)
- [ ] `python -m ruff check .`
- [ ] `python -m ruff format --check .`
- [ ] `python -m mypy`
- [ ] `python scripts/bump_version.py check`

## Risk ve uyumluluk

- [ ] Geriye uyumluluk etkisini kontrol ettim.
- [ ] Yeni veya değişen davranış için test ekledim ya da neden gerekmediğini açıkladım.
- [ ] Hassas ses, embedding veya kullanıcı verisi eklemedim.
- [ ] `major`, `minor` veya `patch` sürüm artışını `bump_version` ile uyguladım.
- [ ] `major` (`1.0.0`) artışı varsa yalnızca sahibin onayıyla `SESATLAS_APPROVE_MAJOR=1` ile yapıldı.
- [ ] Dokümantasyon veya changelog güncellemesi gerekiyorsa yaptım.

## Kırıcı değişiklikler / migration

<!-- Yoksa "Yok" yazın. Varsa: neyin değiştiği, kimin etkilendiği, migration adımı. -->

## Bilinen riskler / takip işleri

<!-- Yoksa "Yok" yazın. -->
