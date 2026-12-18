# -*- coding: utf-8 -*-
"""
BİTİRME PROJESİ - 1. ADIM: Veriyi hazırlama + ilk sınıflama denemesi
====================================================================
Bu dosya yukarıdan aşağı okunacak şekilde yazıldı. Her adımın başında
"NE YAPIYORUZ?" ve "NEDEN?" açıklaması var.

Çalıştırma:  python siniflama_denemesi.py
Gerekenler:  pip install pandas openpyxl scikit-learn
Excel dosyasını bu .py dosyasıyla aynı klasöre koyun.
"""
import re
import warnings
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.svm import LinearSVC
from sklearn.naive_bayes import ComplementNB

warnings.filterwarnings("ignore")
DOSYA = "Random_Sentetik3_2.xlsx"
CIKTI = "ciktilar"          # sonuç dosyaları buraya yazılır
RASTGELE = 42               # sonuçlar her çalıştırmada aynı çıksın diye


# ---------------------------------------------------------------------
# ADIM 1 - VERİYİ OKU
# NEDEN DİKKAT? 'Hata Metinleri' sayfasında BAŞLIK SATIRI YOK.
# pandas varsayılan olarak ilk satırı başlık sanar ve ilk hata cümlesini
# sessizce kaybeder. header=None ile bunu önlüyoruz.
# ---------------------------------------------------------------------
print("ADIM 1: Veri okunuyor...")
metinler = pd.read_excel(DOSYA, sheet_name="Hata Metinleri", header=None,
                         names=["metin", "kod"])
veri1 = pd.read_excel(DOSYA, sheet_name="Sentetik Veri 1")
print(f"  Hata Metinleri: {len(metinler)} satır (başlıksız okundu)")
print(f"  Sentetik Veri 1: {veri1.shape[0]} satır, {veri1.shape[1]} sütun")


# ---------------------------------------------------------------------
# ADIM 2 - METNİ TEMİZLE (normalize et)
# NEDEN? Bilgisayar "Kalibrasyon." ile "kalibrasyon" yı farklı kelime sayar.
# Yazım farklarını ortadan kaldırırsak aynı şeyi anlatan metinler
# gerçekten aynı görünür.
# TÜRKÇE TUZAĞI: Python'da "I".lower() -> "i" olur ama Türkçede "ı" olmalı;
# "İ".lower() ise bozuk bir karakter üretir. Bu yüzden önce kendimiz çeviriyoruz.
# ---------------------------------------------------------------------
def tr_kucuk_harf(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()

def temizle(s: str) -> str:
    s = tr_kucuk_harf(str(s))
    s = re.sub(r"[^\w\s]", " ", s)      # noktalama işaretlerini sil
    s = re.sub(r"\s+", " ", s).strip()  # fazla boşlukları tek boşluk yap
    return s

print("ADIM 2: Metinler temizleniyor...")
metinler["metin_temiz"] = metinler["metin"].map(temizle)


# ---------------------------------------------------------------------
# ADIM 3 - ETİKET KALİTESİ KONTROLÜ  (en önemli adım)
# NEDEN? Sınıflayıcı, etiketlerden öğrenir. Etiketler yanlış ya da
# çelişkiliyse model ne kadar iyi olursa olsun öğrenemez.
#   - 'tekrar'    : aynı metin, aynı kod, birden fazla satır  -> teke indir
#   - 'celiskili' : aynı metin, FARKLI kodlar                 -> eğitimde kullanma
#   - 'temiz'     : tek satır, tek kod
# ---------------------------------------------------------------------
print("ADIM 3: Etiket kalitesi kontrol ediliyor...")
grup = metinler.groupby("metin_temiz")["kod"]
metinler["satir_sayisi"] = grup.transform("size")
metinler["kod_sayisi"] = grup.transform("nunique")
metinler["durum"] = np.where(metinler["kod_sayisi"] > 1, "celiskili",
                     np.where(metinler["satir_sayisi"] > 1, "tekrar", "temiz"))
print("  Durum dağılımı (satır bazında):")
print(metinler["durum"].value_counts().to_string())

# Eğitim seti: çelişkili olanları çıkar, tekrarları teke indir
egitim_havuzu = (metinler[metinler["durum"] != "celiskili"]
                 .drop_duplicates("metin_temiz")
                 .reset_index(drop=True))
print(f"  Modelde kullanılacak benzersiz ve tutarlı metin: {len(egitim_havuzu)}")
print("  Sınıf başına örnek sayısı (dengesizlik var mı?):")
print(egitim_havuzu["kod"].value_counts().sort_index().to_string())


# ---------------------------------------------------------------------
# ADIM 4 - VERİ 1'İ KONTROL ET (Glossary'deki "ÖRNEK LOGIC" kuralları)
# NEDEN? Glossary, verinin hangi kurallara uyması gerektiğini söylüyor.
# Kuralı bozan satırlar ya veri hatasıdır ya da bilerek konmuş tuzaktır.
# Silmiyoruz; 'kural_ihlali' sütunuyla işaretliyoruz ki sonra karar verelim.
# ---------------------------------------------------------------------
print("ADIM 4: Veri 1 mantık kontrolleri...")
v = veri1.copy()
kurallar = {
    "RET_MIKTAR >= NUMUNE_MIKTARI": v["RET_MIKTAR"] >= v["NUMUNE_MIKTARI"],
    "PRT_COMPLETE <= PRT_START": v["PRT_COMPLETE_DATE"] <= v["PRT_START_DATE"],
    "ALT_LIMIT >= UST_LIMIT": v["ALT_LIMIT"] >= v["UST_LIMIT"],
    "FLOW_END <= YARATILMA": v["FLOW_END_DATE"] <= v["YARATILMA_TARIHI"],
    "RET_MIKTAR = 0": v["RET_MIKTAR"] <= 0,
    "NUMERIK_SONUC <= 0": v["NUMERIK_SONUC"] <= 0,
    "(UDF_NO, SIRA_NO) tekrar": v.duplicated(["UDF_NO", "SIRA_NO"], keep=False),
}
v["kural_ihlali"] = ""
for ad, maske in kurallar.items():
    print(f"  {ad:32s}: {int(maske.sum())} satır")
    v.loc[maske, "kural_ihlali"] += ad + "; "

# Birim yazımı: 'Ad' ve 'Adet' aynı şey -> tek yazıma indir
v["OLCU_BIRIMI"] = v["OLCU_BIRIMI"].replace({"Ad": "Adet"})
# Kimlik gibi davranan sayılar aslında kategori; toplama/ortalama anlamsız -> metin yap
for c in ["IS_EMRI", "UDF_NO", "SERI_NO", "PROJE_NO", "KALEM_REV", "MM", "SIRA_NO"]:
    v[c] = v[c].astype(str)
v["kural_ihlali"] = v["kural_ihlali"].str.rstrip("; ")
v["OPERATOR_ACIKLAMA_temiz"] = v["OPERATOR_ACIKLAMA"].map(temizle)


# ---------------------------------------------------------------------
# ADIM 5 - İLK SINIFLAMA DENEMESİ
# Yapı: metin -> sayılara çevir (TF-IDF) -> sınıflayıcı
#   TF-IDF: bir metindeki kelimelerin/harf gruplarının ne kadar ayırt edici
#           olduğunu sayıya çevirir. 'char' sürümü 2-5 harflik parçalara bakar;
#           kısa metinlerde ve Türkçe ek farklarında (çatlak/çatlağı) daha dayanıklıdır.
#   Dummy : "hep en sık sınıfı söyle" modeli. Bizim modelimiz bunu geçmiyorsa
#           hiçbir şey öğrenmemiş demektir. Her zaman bir referans noktası koyun.
# DEĞERLENDİRME: Veri küçük (~240 metin). Tek bir train/test bölmesi şansa
# bağlı olur, bu yüzden 5 katlı çapraz doğrulama (CV) kullanıyoruz.
# Başarı ölçüsü: macro-F1 (her sınıfa eşit ağırlık; küçük sınıfları da cezalandırır).
# ---------------------------------------------------------------------
print("ADIM 5: Modeller karşılaştırılıyor (5 katlı çapraz doğrulama)...")
X = egitim_havuzu["metin_temiz"]
y = egitim_havuzu["kod"]

kelime = lambda: TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
harf = lambda: TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)
modeller = {
    "0) Dummy (en sık sınıf)": DummyClassifier(strategy="most_frequent"),
    "1) Kelime TF-IDF + LinearSVC": make_pipeline(kelime(), LinearSVC(class_weight="balanced")),
    "2) Harf TF-IDF + LinearSVC": make_pipeline(harf(), LinearSVC(class_weight="balanced")),
    "3) Harf TF-IDF + ComplementNB": make_pipeline(harf(), ComplementNB()),
}
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RASTGELE)
sonuc = []
for ad, model in modeller.items():
    s = cross_validate(model, X, y, cv=cv, scoring=["accuracy", "f1_macro"])
    sonuc.append({"model": ad,
                  "dogruluk": s["test_accuracy"].mean(), "dogruluk_std": s["test_accuracy"].std(),
                  "macro_f1": s["test_f1_macro"].mean(), "macro_f1_std": s["test_f1_macro"].std()})
sonuc = pd.DataFrame(sonuc).round(3)
print(sonuc.to_string(index=False))

# En iyi modeli ayrı bir test setinde ayrıntılı incele
en_iyi_ad = sonuc.iloc[1:].sort_values("macro_f1", ascending=False).iloc[0]["model"]
print(f"\nEn iyi model: {en_iyi_ad}")
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=RASTGELE)
model = modeller[en_iyi_ad].fit(Xtr, ytr)
tahmin = model.predict(Xte)
print("\nTest seti sınıf bazlı rapor (precision=tahminlerin kaçı doğru, recall=gerçeklerin kaçı bulundu):")
print(classification_report(yte, tahmin, zero_division=0))

# En çok karışan sınıf çiftleri: hangi kategoriler birbirine benziyor?
etiketler = sorted(y.unique())
cm = pd.DataFrame(confusion_matrix(yte, tahmin, labels=etiketler), index=etiketler, columns=etiketler)
karisim = [(g, t, int(cm.loc[g, t])) for g in etiketler for t in etiketler if g != t and cm.loc[g, t] > 0]
karisim = pd.DataFrame(karisim, columns=["gercek", "tahmin", "adet"]).sort_values("adet", ascending=False)
print("En sık karışan çiftler:")
print(karisim.head(8).to_string(index=False))


# ---------------------------------------------------------------------
# ADIM 6 - VERİ 1'E UYGULA
# Tüm temiz veriyle modeli yeniden eğitip Veri 1'deki 1000 açıklamaya kod tahmin ettiriyoruz.
# 'skor' modelin kendinden ne kadar emin olduğunu gösterir (yüksek = daha emin).
# UYARI: Veri 1'deki metinlerin hepsi Hata Metinleri'nde var, yani model bunları
# eğitimde GÖRDÜ. Buradaki "başarı" ölçüm değil, sadece ardışık adımlar için bir çıktı.
# Gerçek başarı ölçümü ADIM 5'teki çapraz doğrulamadır.
# ---------------------------------------------------------------------
print("\nADIM 6: Veri 1'e tahmin ekleniyor...")
son_model = modeller[en_iyi_ad].fit(X, y)
v["tahmin_kod"] = son_model.predict(v["OPERATOR_ACIKLAMA_temiz"])
v["tahmin_skor"] = son_model.decision_function(v["OPERATOR_ACIKLAMA_temiz"]).max(axis=1).round(3)
uyum = (v["tahmin_kod"] == v["KSYM_KOK_NEDEN"]).mean()
print(f"  Tahmin ile KSYM_KOK_NEDEN uyumu: %{uyum*100:.1f}  (rastgele düzey ~%7-10)")


# ---------------------------------------------------------------------
# ADIM 7 - ÇIKTILARI KAYDET
# ---------------------------------------------------------------------
import os
from openpyxl.styles import Font
os.makedirs(CIKTI, exist_ok=True)
with pd.ExcelWriter(f"{CIKTI}/hazirlanan_veri.xlsx", engine="openpyxl") as w:
    metinler.drop(columns=["satir_sayisi", "kod_sayisi"]).to_excel(w, sheet_name="Hata Metinleri (kontrollu)", index=False)
    egitim_havuzu[["metin", "metin_temiz", "kod"]].to_excel(w, sheet_name="Egitim seti", index=False)
    sonuc.to_excel(w, sheet_name="Model karsilastirma", index=False)
    karisim.to_excel(w, sheet_name="Karisan siniflar", index=False)
    v[["UDF_NO", "IS_EMRI", "YARATILMA_TARIHI", "Grup Bşk.", "PROJE_ADI", "OPERASYON_ADI", "KRITER",
       "OPERATOR_ACIKLAMA", "KSYM_KOK_NEDEN", "tahmin_kod", "tahmin_skor", "kural_ihlali"]
      ].to_excel(w, sheet_name="Veri1 tahminli", index=False)
    for ws in w.book.worksheets:                      # okunur görünüm
        for hucre in ws[1]:
            hucre.font = Font(name="Arial", bold=True)
        for kol in ws.columns:
            ws.column_dimensions[kol[0].column_letter].width = min(
                60, max(12, max(len(str(c.value or "")) for c in kol[:50]) + 2))
        ws.freeze_panes = "A2"
print(f"\nBitti. Sonuçlar '{CIKTI}/hazirlanan_veri.xlsx' dosyasında.")
