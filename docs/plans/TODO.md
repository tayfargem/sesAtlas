feat: API güvenlik ve veri yönetişimi — auth, rol kontrolü, rate limit, CORS, retention/hard-delete, encryption-at-rest, embedding silme doğrulaması ve audit olayları

feat: api/app.py (~2050 satır) orkestrasyonunu application/ servislerine böl (benchmark config override, veri kaynağı importu, ses kaynağı çözümleme)
feat: hybrid/evidence ağırlıklarını validation verisiyle otomatik ayarla (optuna / scikit-optimize)
feat: reference/centroid evidence için öğrenilmiş non-linear birleştirici (logistic/MLP)
feat: simhash_codes yerine öğrenilmiş ikili kodlar (triplet loss / product quantization)

feat: analysis_window_seconds önerisini (120–180 sn) gerçek çağrı kayıtlarıyla doğrula
feat: transfer/sayıcı tespiti için ayrı ses analiz modülü

feat: domain kalibrasyonu, klasör benchmark sızıntısı, stereo eşik, zengin kalite ölçüsü, pencere örnekleme, Hybrid ablation, SER frame-level birleştirme ve VAD/config alternatifleri (FireRedVAD, EEND-VC, VBx, PLDA) gerçek veri matrisiyle doğrula
