import streamlit as st
import pandas as pd
import sqlite3
from datetime import datetime, timedelta
import plotly.express as px
import math

# =====================================================================
# 📌 SİSTEM PARAMETRELERİ (IE VE ME ORTAK VERİ HAVUZU)
# Kaynak: 22 Kasım 2026'da dondurulan ortak değerler (IE-1 güncel raporu, A1 yolu)
# =====================================================================
# IE-1 Parametreleri (Kapasite ve Talep Modeli)
GUNLUK_YEMEK_PORSIYONU = 125        # IE-1 A1: 4 tamburla pilot kapasite (porsiyon/gün); 140'ta 5. tambur gerekir
PORSIYON_BASINA_ATIK_KG = 0.12      # IE-1: Literatüre dayalı tasarım varsayımı, ±%25 duyarlılık (kg/porsiyon)
TALAS_ORANI = 0.33                  # IE-1: Islak atık başına hava kurusu talaş (kg/kg), r_c; C:N 25,9, nem %58,9
YIGIN_YOGUNLUGU_KG_L = 0.55         # IE-1: Karışım yığın yoğunluğu (kg/L)
DOLULUK_ORANI = 0.65                # IE-1: Tambur doluluk oranı f (%35 hava boşluğu)
DONGU_SURESI_GUN = 20               # IE-1: Kapasite modelindeki kalış süresi (gün); 21 gün kaldırıldı
KALIS_SURESI_GUN = 20               # IE-2: Tamburda kalış süresi (5 dolum + 15 kapalı, gün)
DOLUM_SURESI_GUN = 5                # IE-1/IE-2: Bir tamburun atık kabul ettiği gün sayısı
YILLIK_CALISMA_GUNU = 365           # IE-1/IE-3: Yemekhane her gün açık (gün/yıl)

# IE-2 Parametreleri (Çizelgeleme) - işletme denemesiyle kalibre edilecek
KOMPOST_VERIM_ORANI = 0.40          # IE-1: Toplam karışıma göre olgun kompost oranı Y_mix (IE-1, IE-2, IE-3 ortak)
DONDURME_SURESI_DK = 1.0            # IE-2: Tambur başına günlük döndürme süresi (ME-2: yaklaşık 60 s)
GUNLUK_DOLUM_SURESI_DK = 15.0       # IE-2: Günlük atık ayırma + talaş karıştırma + yükleme (yer tutucu)
BOSALTMA_SURESI_DK = 60.0           # IE-2: Parti başına boşaltma ve olgunlaştırma alanına taşıma (yer tutucu)

# IE-3 Parametreleri (Azra, 3 Aralık: 3 tedarikçiden tarihli piyasa fiyatları)
GUBRE_KG_FIYATI_TL = 15.42          # IE-3: İkame edilen organik gübre fiyatı (TL/kg)
BERTARAF_TASARRUFU_TL_KG = 3.41     # IE-3: Atık bertaraf tarifesi + çöp torbası tasarrufu (TL/kg ham atık)
TAMBUR_BIRIM_MALIYETI_TL = 50223.85 # IE-3: Tambur başına malzeme, redüktör ve atölye maliyeti (TL)
SAHA_HAZIRLIK_TL = 12000.0          # IE-3: Beton zemin ve olgunlaştırma sundurması (TL, bir kez)
BAKIM_ORANI = 0.03                  # IE-3: Yıllık bakım, CAPEX'in %3'ü
TALAS_LOJISTIK_TL = 3600.0          # IE-3: Yıllık talaş taşıma rezervi (TL)
SAATLIK_ISCILIK_TL = 178.73         # IE-3: 2026 asgari ücret işveren maliyeti / 225 saat (TL/saat)
MARR = 0.12                         # IE-3: İskonto oranı

# ME Parametreleri
TAMBUR_HACMI_L = 300.0              # IE-1/ME-1: Tambur iç hacmi (L)
TAMBUR_YARICAPI_M = 0.30            # Ortak değer: iç yarıçap r1 (Ø600 mm, ME-1/ME-3)
TAMBUR_UZUNLUK_M = 1.06             # Ortak değer: tambur iç boyu L (ME-1/ME-3)
BOS_TAMBUR_KUTLESI_KG = 72.9        # ME-1: Boş tambur kütlesi (gövde, kapaklar, yalıtım)
EN_KOTU_YOGUNLUK_KG_M3 = 800.0      # ME-1: Dayanım ve tork hesabındaki en kötü durum yoğunluğu
INSAN_KOL_KUVVETI_N = 150.0         # ME-2: Operatör manuel çevirme kuvveti (N)
KOL_UZUNLUGU_M = 0.4                # ME-2: Krank kolu uzunluğu (ME-1 ve ME-2 ortak, m)
ME2_DISLI_VERIMI = 0.85             # ME-2: Dişli kutusu verimi (varsayım; sonsuz vidada katalogdan doğrulanacak)
ME2_SECILEN_ORAN = 10               # ME-2: Seçilen dişli oranı (Çifcioğlu CFC 110 sonsuz vidalı, ön seçim)
ME2_YATAK_SURTUNMESI_NM = 0.1       # ME-2: Yatak sürtünme torku (N·m)
ME2_REDUKTOR = "Çifcioğlu CFC 110 sonsuz vidalı, 10:1"
HEDEF_IC_SICAKLIK_C = 60.0          # ME-3: Termofilik evre iç sıcaklık (°C)
DIS_ORTAM_SICAKLIK_C = 0.0          # ME-3: Kış şartları dış ortam (°C)
CELIK_KALINLIGI_M = 0.002           # ME-3: AISI 304 gövde kalınlığı (m)
KAPAK_KALINLIGI_M = 0.003           # ME-1/ME-3: Uç kapak kalınlığı (m)
CELIK_K_KATSAYISI = 15.0            # ME-3: Paslanmaz çelik ısı iletim katsayısı (W/m.K)
YALITIM_K_KATSAYISI = 0.026         # ME-3: Poliüretan köpük ısı iletim katsayısı (W/m.K)
H_IC = 25.0                         # ME-3: İç taşınım katsayısı (W/m².K)
H_DIS = 10.0                        # ME-3: Dış doğal taşınım katsayısı (W/m².K)
SECILEN_YALITIM_MM = 50             # ME-3: Seçilen poliüretan kalınlığı (mm)

# Türetilmiş değerler (IE-1 Denklem 2-8)
FAYDALI_HACIM_L = TAMBUR_HACMI_L * DOLULUK_ORANI                      # V_eff
MAKS_KARISIM_KG = FAYDALI_HACIM_L * YIGIN_YOGUNLUGU_KG_L              # M_max
GUNLUK_ATIK_KG = GUNLUK_YEMEK_PORSIYONU * PORSIYON_BASINA_ATIK_KG     # W_day
GUNLUK_KARISIM_KG = GUNLUK_ATIK_KG * (1 + TALAS_ORANI)                # M_day
GUNLUK_KARISIM_L = GUNLUK_KARISIM_KG / YIGIN_YOGUNLUGU_KG_L           # V_day
TAMBUR_SAYISI = math.ceil(GUNLUK_KARISIM_L * DONGU_SURESI_GUN / FAYDALI_HACIM_L)  # K
# =====================================================================

# --- VERİTABANI BAĞLANTISI (SQLite) ---
conn = sqlite3.connect('kompost_sistemi.db', check_same_thread=False)
c = conn.cursor()
c.execute('''
    CREATE TABLE IF NOT EXISTS uretim_partileri (
        parti_no INTEGER PRIMARY KEY AUTOINCREMENT,
        baslangic_tarihi DATE,
        bitis_tarihi DATE,
        atik_miktari_kg REAL,
        karbon_miktari_kg REAL,
        durum TEXT,
        tambur_no INTEGER
    )
''')
# Eski veritabanlarında tambur sütunu yoksa ekle
if 'tambur_no' not in [s[1] for s in c.execute("PRAGMA table_info(uretim_partileri)")]:
    c.execute("ALTER TABLE uretim_partileri ADD COLUMN tambur_no INTEGER DEFAULT 1")
conn.commit()

def parti_sil(p_no):
    c.execute("DELETE FROM uretim_partileri WHERE parti_no=?", (p_no,))
    conn.commit()

def tambur_dolu_mu(tambur, baslangic, bitis):
    # Aynı tamburda tarih aralığı çakışan parti var mı?
    c.execute("SELECT COUNT(*) FROM uretim_partileri WHERE tambur_no=? AND baslangic_tarihi < ? AND bitis_tarihi > ?",
              (tambur, bitis.isoformat(), baslangic.isoformat()))
    return c.fetchone()[0] > 0

def dongu_plani(k, dolum_gun, dongu_gun, ufuk_gun):
    # Dolum pencerelerini, en erken boşalan tambura sırayla atar; atık kabul edilemeyen günleri sayar
    serbest = [0] * k
    plan, t, bosluk = [], 0, 0
    while t < ufuk_gun:
        i = min(range(k), key=lambda j: serbest[j])
        bas = max(t, serbest[i])
        bosluk += bas - t
        plan.append({"tambur": i + 1, "bas": bas, "dolum_bit": bas + dolum_gun, "bitis": bas + dongu_gun})
        serbest[i] = bas + dongu_gun
        t = bas + dolum_gun
    return plan, bosluk

def isi_kaybi_w(yalitim_mm):
    # ME-3 silindirik ısıl direnç ağı: iç taşınım + çelik + yalıtım + dış taşınım
    r1 = TAMBUR_YARICAPI_M
    r2 = r1 + CELIK_KALINLIGI_M
    r3 = r2 + yalitim_mm / 1000
    L = TAMBUR_UZUNLUK_M
    r_ic = 1 / (2 * math.pi * r1 * L * H_IC)
    r_celik = math.log(r2 / r1) / (2 * math.pi * CELIK_K_KATSAYISI * L)
    r_yalitim = math.log(r3 / r2) / (2 * math.pi * YALITIM_K_KATSAYISI * L)
    r_dis = 1 / (2 * math.pi * r3 * L * H_DIS)
    dT = HEDEF_IC_SICAKLIK_C - DIS_ORTAM_SICAKLIK_C
    q_govde = dT / (r_ic + r_celik + r_yalitim + r_dis)
    # İki uç kapak: tek boyutlu düzlem duvar, iç dairesel alan; iki kapak paralel
    a_kapak = math.pi * r1 ** 2
    r_kapak = (1 / H_IC + KAPAK_KALINLIGI_M / CELIK_K_KATSAYISI + (yalitim_mm / 1000) / YALITIM_K_KATSAYISI + 1 / H_DIS) / a_kapak
    return q_govde + 2 * dT / r_kapak

# --- ARAYÜZ ANA AYARLARI ---
st.set_page_config(page_title="MÜH401 Karar Destek Sistemi", layout="wide", page_icon="⚙️")
st.title("♻️ Mekanik Kompost Tamburu - Karar Destek Sistemi (DSS)")

# Kural 1: Geçici Veri Uyarısı
st.warning("**DİKKAT:** Parametreler 26 Kasım'da duyurulan ortak değerlerdir (125 porsiyon, talaş 0,33, 4 tambur, 20 gün). Yükleme ve boşaltma süreleri pilotta ölçülene kadar varsayımdır. Kayıtlı partiler test verisidir.")

# --- SOL MENÜ: YENİ VERİ GİRİŞİ ---
st.sidebar.header("📥 Operasyonel Veri Girişi (Batch)")
with st.sidebar.form("veri_giris_formu"):
    tambur = st.selectbox("Tambur", list(range(1, TAMBUR_SAYISI + 1)), format_func=lambda x: f"Tambur {x}")
    tarih = st.date_input("Dolum Başlangıç Tarihi", datetime.today())
    atik_kg = st.number_input("Toplam Yemek Atığı (kg)", min_value=0.0, format="%.1f",
                              help=f"{DOLUM_SURESI_GUN} günlük dolum süresince tambura girecek toplam atık")
    onerilen_talas = atik_kg * TALAS_ORANI

    if atik_kg > 0:
        st.info(f"💡 IE-1 karışım oranına (r_c = {TALAS_ORANI}) göre önerilen talaş: **{onerilen_talas:.1f} kg**")

    talas_kg = st.number_input("Eklenen Talaş (kg)", min_value=0.0, value=float(onerilen_talas) if atik_kg > 0 else 0.0, format="%.1f")
    kaydet_btn = st.form_submit_button("Üretim Döngüsünü Başlat")

    if kaydet_btn and atik_kg > 0:
        bitis = tarih + timedelta(days=KALIS_SURESI_GUN)
        if atik_kg + talas_kg > MAKS_KARISIM_KG:
            st.error(f"Kapasite aşıldı: karışım {atik_kg + talas_kg:.1f} kg > M_max = {MAKS_KARISIM_KG:.2f} kg (%{DOLULUK_ORANI*100:.0f} doluluk).")
        elif tambur_dolu_mu(tambur, tarih, bitis):
            st.error(f"Tambur {tambur} bu tarih aralığında başka bir partiyle meşgul.")
        else:
            c.execute("INSERT INTO uretim_partileri (baslangic_tarihi, bitis_tarihi, atik_miktari_kg, karbon_miktari_kg, durum, tambur_no) VALUES (?, ?, ?, ?, ?, ?)",
                      (tarih.isoformat(), bitis.isoformat(), atik_kg, talas_kg, 'Aktif', tambur))
            conn.commit()
            st.success("Yeni üretim partisi sisteme kaydedildi.")
            st.rerun()

# --- VERİTABANINDAN AKTİF VERİLERİN ÇEKİLMESİ ---
df = pd.read_sql_query("SELECT * FROM uretim_partileri ORDER BY tambur_no, baslangic_tarihi", conn)
if not df.empty:
    df['baslangic_tarihi'] = pd.to_datetime(df['baslangic_tarihi'])
    df['bitis_tarihi'] = pd.to_datetime(df['bitis_tarihi'])
    bugun = pd.to_datetime(datetime.today().date())
    df['gecen_gun'] = (bugun - df['baslangic_tarihi']).dt.days
    df['gecen_gun'] = df['gecen_gun'].apply(lambda x: min(max(x, 0), KALIS_SURESI_GUN))
    df = df.reset_index(drop=True)
    df['Gosterim_No'] = df.index + 1

    st.sidebar.markdown("---")
    csv = df.to_csv(index=False).encode('utf-8-sig')
    st.sidebar.download_button(label="📥 DSS Raporunu Dışa Aktar (.csv)", data=csv, file_name='MÜH401_Sistem_Raporu.csv', mime='text/csv')

# =====================================================================
# Kural 3: SEKME (TAB) HİYERARŞİSİ
# =====================================================================
tabs = st.tabs([
    "🏠 WBS & Ekip",
    "⚖️ IE-1: Kapasite",
    "📋 IE-2: Çizelgeleme",
    "💰 IE-3: Finans",
    "📐 ME-1: Mekanik Tasarım",
    "⚙️ ME-2: Kinematik",
    "🔥 ME-3: Termodinamik"
])

tab_wbs, tab_ie1, tab_ie2, tab_ie3, tab_me1, tab_me2, tab_me3 = tabs

# -----------------------------------------------------------
# SEKME 1: WBS & EKİP
# -----------------------------------------------------------
with tab_wbs:
    st.header("Kurumsal Ekip Dağılımı ve İş Kırılım Yapısı (WBS)")
    st.markdown("Kampüs atık yönetimi projesi kapsamında görev alan disiplinler arası (Endüstri ve Makine) mühendislik ekibinin güncel organizasyon şeması aşağıda belirtilmiştir.")

    # Kural 2: Kesin Ekip Dağılımı
    st.markdown("""
    *   **Proje Lideri:** Yusuf Bora Çavdar
    *   **Endüstri Ekibi:**
        *   **IE-1 (Kapasite & Talep):** Semih Bora Çiftçi & Efe Çamlık
        *   **IE-2 (Çizelgeleme & Proje Yönetimi):** Yusuf Bora Çavdar
        *   **IE-3 (Finans & ROI):** Azra Sıla Cömert
    *   **Makine Ekibi:**
        *   **ME-1 (Kapasite, Kütle & Statik):** Çağatay Çetinkaya & Akif Emir Bilici
        *   **ME-2 (Kinematik & Redüktör):** Mehmet Kayhan & Hüseyin Onur Çolaker
        *   **ME-3 (Termodinamik & Isı Transferi):** Sezginhan Binay & Ramazan Çalgıcı
    """)

# -----------------------------------------------------------
# SEKME 2: IE-1 KAPASİTE
# -----------------------------------------------------------
with tab_ie1:
    st.header("IE-1: Tesis Kapasite ve Talep Modellemesi")
    st.markdown("Günlük porsiyon sayısından günlük karışım hacmine, oradan {DONGU_SURESI_GUN} günlük kalış süresi boyunca gereken tambur adedine geçiş (IE-1 kapasite modeli).".format(DONGU_SURESI_GUN=DONGU_SURESI_GUN))

    st.latex(r"W_{day} = N \cdot w \qquad M_{day} = W_{day}(1 + r_c) \qquad V_{day} = M_{day} / d")
    st.latex(r"V_{eff} = V_{drum} \cdot f \qquad K = \left\lceil \frac{V_{day} \cdot T_{cycle}}{V_{eff}} \right\rceil")

    c1, c2, c3 = st.columns(3)
    c1.metric("Günlük Porsiyon (N)", f"{GUNLUK_YEMEK_PORSIYONU}")
    c1.metric("Günlük Ham Atık (W_day)", f"{GUNLUK_ATIK_KG:.2f} kg")
    c2.metric("Günlük Karışım (M_day)", f"{GUNLUK_KARISIM_KG:.2f} kg")
    c2.metric("Günlük Karışım Hacmi (V_day)", f"{GUNLUK_KARISIM_L:.2f} L")
    c3.metric(f"{DONGU_SURESI_GUN} Günlük Hacim İhtiyacı", f"{GUNLUK_KARISIM_L * DONGU_SURESI_GUN:.2f} L")
    c3.metric("Gerekli Tambur Adedi (K)", f"{TAMBUR_SAYISI} × {TAMBUR_HACMI_L:.0f} L")

# -----------------------------------------------------------
# SEKME 3: IE-2 ÇİZELGELEME
# -----------------------------------------------------------
with tab_ie2:
    st.header("IE-2: Kesikli Üretim (Batch) Çizelgelemesi ve Kütle Dengesi")
    st.markdown("Tambur bazlı dolum/kapalı süreç takibi, sıralı dolum planının sürekliliği, kütle dengesi ve operatör iş emirleri.")

    st.latex(r"M_{harvest} = (M_{waste} + M_{sawdust}) \times \eta_{yield}")

    # --- Döngüsel plan analizi ---
    st.subheader("Sıralı Dolum Planı ve Süreklilik Kontrolü")
    st.latex(r"\text{Süreklilik: } K \cdot F \ge T_{cycle} \qquad \text{Kapasite: } F \cdot V_{day} \le V_{eff}")
    p1, p2, p3 = st.columns(3)
    k_plan = p1.number_input("Tambur adedi (K)", min_value=1, value=TAMBUR_SAYISI, step=1)
    f_plan = p2.number_input("Dolum penceresi (F, gün)", min_value=1, value=DOLUM_SURESI_GUN, step=1)
    t_plan = p3.number_input("Tamburda kalış (T_cycle, gün)", min_value=1, value=KALIS_SURESI_GUN, step=1)
    plan, bosluk = dongu_plani(k_plan, f_plan, t_plan, 84)
    dolum_hacmi = f_plan * GUNLUK_KARISIM_L

    m1, m2, m3 = st.columns(3)
    m1.metric("Dolum Başına Hacim (F·V_day)", f"{dolum_hacmi:.1f} L", f"{FAYDALI_HACIM_L - dolum_hacmi:.1f} L boşluk", delta_color="normal" if dolum_hacmi <= FAYDALI_HACIM_L else "inverse")
    m2.metric("K·F / T_cycle", f"{k_plan * f_plan} / {t_plan} gün")
    m3.metric("Atık Kabul Edilemeyen Gün (84 gün)", f"{bosluk} gün")
    if dolum_hacmi > FAYDALI_HACIM_L:
        st.error("Dolum penceresi tamburun faydalı hacmini aşıyor.")
    if bosluk > 0:
        st.warning(f"Tüm tamburlar kapalı süreçteyken {bosluk} gün boyunca atık kabul edilemiyor; K veya F artırılmalı ya da ara depolama planlanmalı.")

    plan_bas = pd.to_datetime(datetime.today().date())
    plan_satir = []
    for p in plan:
        plan_satir.append({"Tambur": f"Tambur {p['tambur']}", "Faz": "Dolum", "Başlangıç": plan_bas + timedelta(days=p['bas']), "Bitiş": plan_bas + timedelta(days=p['dolum_bit'])})
        plan_satir.append({"Tambur": f"Tambur {p['tambur']}", "Faz": "Kapalı süreç", "Başlangıç": plan_bas + timedelta(days=p['dolum_bit']), "Bitiş": plan_bas + timedelta(days=p['bitis'])})
    fig_plan = px.timeline(pd.DataFrame(plan_satir), x_start="Başlangıç", x_end="Bitiş", y="Tambur", color="Faz", height=280)
    fig_plan.update_yaxes(autorange="reversed")
    st.plotly_chart(fig_plan, width="stretch")

    gunluk_isgucu_dk = k_plan * DONDURME_SURESI_DK + GUNLUK_DOLUM_SURESI_DK + BOSALTMA_SURESI_DK / f_plan
    st.metric("Tahmini Günlük İşgücü (yükleme ve boşaltma süreleri varsayım)", f"{gunluk_isgucu_dk:.0f} dk/gün ≈ {gunluk_isgucu_dk / 60:.2f} adam-saat")

    # --- Gerçekleşen partiler ---
    st.subheader("Kayıtlı Partiler")
    if not df.empty:
        gantt = []
        for _, row in df.iterrows():
            dolum_bitis = row['baslangic_tarihi'] + timedelta(days=DOLUM_SURESI_GUN)
            gantt.append({"Tambur": f"Tambur {row['tambur_no']}", "Faz": "Dolum", "Başlangıç": row['baslangic_tarihi'], "Bitiş": dolum_bitis})
            gantt.append({"Tambur": f"Tambur {row['tambur_no']}", "Faz": "Kapalı süreç", "Başlangıç": dolum_bitis, "Bitiş": row['bitis_tarihi']})
        fig = px.timeline(pd.DataFrame(gantt), x_start="Başlangıç", x_end="Bitiş", y="Tambur", color="Faz", height=300)
        fig.update_yaxes(autorange="reversed")
        st.plotly_chart(fig, width="stretch")

        st.subheader("Saha Operasyonları ve İşçi Yönergeleri")
        cols = st.columns(3)
        for index, row in df.iterrows():
            with cols[index % 3]:
                with st.container(border=True):
                    # Detaylı Tarih ve Kütle Verileri
                    baslangic_str = row['baslangic_tarihi'].strftime('%d.%m.%Y')
                    bitis_str = row['bitis_tarihi'].strftime('%d.%m.%Y')

                    st.markdown(f"### Tambur {row['tambur_no']} · Parti #{row['Gosterim_No']} | Gün: {row['gecen_gun']}/{KALIS_SURESI_GUN}")
                    st.progress(row['gecen_gun'] / KALIS_SURESI_GUN)

                    st.markdown(f"**📅 Süreç:** {baslangic_str} ➡️ {bitis_str}")
                    st.markdown(f"**🍏 Yemek Atığı:** {row['atik_miktari_kg']} kg")
                    st.markdown(f"**🪵 Talaş:** {row['karbon_miktari_kg']} kg")

                    toplam_girdi = row['atik_miktari_kg'] + row['karbon_miktari_kg']
                    beklenen_cikti = toplam_girdi * KOMPOST_VERIM_ORANI
                    st.markdown(f"🌱 **Beklenen Hasat (Kütle Dengesi):** {beklenen_cikti:.1f} kg")
                    st.markdown(f"📦 **Doluluk:** {toplam_girdi / MAKS_KARISIM_KG * 100:.0f}% (M_max = {MAKS_KARISIM_KG:.2f} kg)")

                    st.markdown("---")
                    st.markdown("👷 **İşçi Operasyon Yönergesi:**")

                    if row['gecen_gun'] >= KALIS_SURESI_GUN:
                        st.error(f"🛑 SÜREÇ TAMAMLANDI. Tamburu bugün ({bitis_str}) boşaltın. Çıkan materyali olgunlaştırma alanına sevk edin.")
                    elif row['gecen_gun'] < DOLUM_SURESI_GUN:
                        st.info(f"📥 Dolum fazı ({row['gecen_gun'] + 1}/{DOLUM_SURESI_GUN}. gün). Günlük atığı ayıklayıp talaşla karıştırarak yükleyin, ardından tamburu döndürün.")
                    else:
                        st.warning("⏳ Kapalı süreç. Yeni atık eklemeyin; oksijen sirkülasyonu için tamburu günde bir kez döndürün.")

                    if st.button("🗑️ Kaydı Sil", key=f"sil_{row['parti_no']}"):
                        parti_sil(row['parti_no'])
                        st.rerun()
    else:
        st.warning("Aktif üretim partisi (batch) bulunmuyor. Operasyonel veri girişi beklenmektedir.")

# -----------------------------------------------------------
# SEKME 4: IE-3 FİNANS
# -----------------------------------------------------------
with tab_ie3:
    st.header("IE-3: Mühendislik Ekonomisi ve Yatırım Getirisi (ROI)")
    st.markdown("Yatırım (CAPEX), yıllık işletme maliyeti (OPEX) ve gübre ile atık bertarafından sağlanan tasarrufla geri ödeme analizi. Fiyatlar IE-3'ün tarihli piyasa araştırmasından alınmıştır.")

    toplam_capex = TAMBUR_SAYISI * TAMBUR_BIRIM_MALIYETI_TL + SAHA_HAZIRLIK_TL
    yillik_atik_kg = GUNLUK_ATIK_KG * YILLIK_CALISMA_GUNU
    yillik_kompost_kg = GUNLUK_KARISIM_KG * YILLIK_CALISMA_GUNU * KOMPOST_VERIM_ORANI
    yillik_tasarruf = yillik_kompost_kg * GUBRE_KG_FIYATI_TL + yillik_atik_kg * BERTARAF_TASARRUFU_TL_KG
    yillik_isgucu_saat = (TAMBUR_SAYISI * DONDURME_SURESI_DK + GUNLUK_DOLUM_SURESI_DK + BOSALTMA_SURESI_DK / DOLUM_SURESI_GUN) * YILLIK_CALISMA_GUNU / 60
    senaryo = st.radio("İşçilik senaryosu", ["Mevcut personel (ek işçilik maliyeti yok)", "Yeni personel (saatlik ücretle)"], horizontal=True)
    iscilik = 0.0 if senaryo.startswith("Mevcut") else yillik_isgucu_saat * SAATLIK_ISCILIK_TL
    yillik_opex = toplam_capex * BAKIM_ORANI + TALAS_LOJISTIK_TL + iscilik
    net_nakit = yillik_tasarruf - yillik_opex
    anuite = (1 - (1 + MARR) ** -5) / MARR
    npv5 = -toplam_capex + net_nakit * anuite
    roi5 = (5 * net_nakit - toplam_capex) / toplam_capex

    st.latex(r"CAPEX = K \times C_{tambur} + C_{saha} \qquad S = M_{kompost} P_{gübre} + M_{atık} P_{bertaraf}")
    st.latex(r"SPP = \frac{CAPEX}{S - OPEX} \qquad ROI_5 = \frac{5(S - OPEX) - CAPEX}{CAPEX}")

    c1, c2, c3 = st.columns(3)
    c1.metric(f"Toplam CAPEX ({TAMBUR_SAYISI} Tambur)", f"{toplam_capex:,.0f} ₺")
    c1.metric("Yıllık OPEX", f"{yillik_opex:,.0f} ₺", f"İşçilik {iscilik:,.0f} ₺ ({yillik_isgucu_saat:.0f} saat)", delta_color="off")
    c2.metric("Yıllık Tasarruf", f"{yillik_tasarruf:,.0f} ₺", f"{yillik_kompost_kg:,.0f} kg kompost, {yillik_atik_kg:,.0f} kg atık", delta_color="off")
    c2.metric("Yıllık Net Nakit Akışı", f"{net_nakit:,.0f} ₺")
    c3.metric("Basit Geri Ödeme", f"{toplam_capex / net_nakit:.1f} yıl" if net_nakit > 0 else "Geri ödemiyor")
    c3.metric("5 Yıllık ROI / NBD (%12)", f"%{roi5 * 100:.0f}", f"NBD {npv5:,.0f} ₺", delta_color="off")

    if not df.empty:
        toplam_beklenen_gubre = (df['atik_miktari_kg'] + df['karbon_miktari_kg']).sum() * KOMPOST_VERIM_ORANI
        st.metric("Kayıtlı Partilerden Beklenen Tasarruf", f"+ {toplam_beklenen_gubre * GUBRE_KG_FIYATI_TL:,.2f} ₺")

# -----------------------------------------------------------
# SEKME 5: ME-1 MEKANİK TASARIM
# -----------------------------------------------------------
with tab_me1:
    st.header("ME-1: Kütle, Statik Dayanım ve Şaft Tasarımı")
    st.markdown("Tambur hacmi, dönen kütle ve şaft eğilme gerilmesi. **Malzeme ve mil sonuçları ME-1 raporundan alınmıştır; ortak tambur ölçüsü Ø600 × 1060 mm'dir.**")

    tambur_hacmi = math.pi * (TAMBUR_YARICAPI_M ** 2) * TAMBUR_UZUNLUK_M
    donen_kutle = MAKS_KARISIM_KG + BOS_TAMBUR_KUTLESI_KG

    st.latex(r"V_{tambur} = \pi \cdot r^2 \cdot L")
    st.latex(r"\sigma_{egilme} = \frac{M \cdot c}{I} \le \frac{S_y}{n}")

    col_m1_1, col_m1_2 = st.columns(2)
    col_m1_1.metric("Tambur Yarıçapı (r) & Uzunluk (L)", f"{TAMBUR_YARICAPI_M}m x {TAMBUR_UZUNLUK_M}m")
    col_m1_1.metric("Teorik İç Hacim (V)", f"{tambur_hacmi * 1000:.0f} L")

    col_m1_2.metric("Maks. Islak Karışım (M_max)", f"{MAKS_KARISIM_KG:.2f} kg")
    col_m1_2.metric("Toplam Dönen Kütle", f"{donen_kutle:.2f} kg")
    col_m1_2.metric("Malzeme / Akma Dayanımı", "AISI 304 ≈ 215 MPa, Ø55 mm mil (ME-1)")

# -----------------------------------------------------------
# SEKME 6: ME-2 KİNEMATİK
# -----------------------------------------------------------
with tab_me2:
    st.header("ME-2: Kinematik Analiz ve Redüktör (Dişli) Tasarımı")
    st.markdown("Elle döndürme için dengesiz tork, dişli oranı ve gereken el kuvveti. Dengesiz tork ME-1 ve ME-2'nin ortak değeridir: üst sınır yarı dolu tambur ve 800 kg/m³ ile, normal değer %65 doluluk ve 550 kg/m³ ile hesaplanır (ideal silindir ve homojen yoğunluk varsayımı).")

    # Dengesiz tork: malzemenin yarım daire (üst sınır) veya %65'lik daire kesiti olarak duvara yığıldığı durum
    r = TAMBUR_YARICAPI_M
    hacim_m3 = math.pi * r ** 2 * TAMBUR_UZUNLUK_M
    m_ust = hacim_m3 * 0.5 * EN_KOTU_YOGUNLUK_KG_M3
    tork_ust = m_ust * 9.81 * 4 * r / (3 * math.pi)
    alt, ust = math.pi, 2 * math.pi            # %65 doluluk için kesit açısı (θ − sinθ = 2π·f)
    for _ in range(60):
        orta = (alt + ust) / 2
        if orta - math.sin(orta) < 2 * math.pi * DOLULUK_ORANI:
            alt = orta
        else:
            ust = orta
    teta = (alt + ust) / 2
    kacik_nominal = 4 * r * math.sin(teta / 2) ** 3 / (3 * (teta - math.sin(teta)))
    tork_nominal = MAKS_KARISIM_KG * 9.81 * kacik_nominal

    gerekli_tork = tork_ust + ME2_YATAK_SURTUNMESI_NM
    insan_torku = INSAN_KOL_KUVVETI_N * KOL_UZUNLUGU_M
    minimum_oran = gerekli_tork / (insan_torku * ME2_DISLI_VERIMI)
    cikis_torku = insan_torku * ME2_SECILEN_ORAN * ME2_DISLI_VERIMI
    gerekli_kuvvet = gerekli_tork / (KOL_UZUNLUGU_M * ME2_SECILEN_ORAN * ME2_DISLI_VERIMI)

    st.latex(r"T_{max} = m_{1/2} \cdot g \cdot \frac{4R}{3\pi} \qquad T_{input} = F \cdot L_{krank}")
    st.latex(r"i_{min} = \frac{T_{max} + T_{f}}{T_{input} \cdot \eta} \qquad F_{gerekli} = \frac{T_{max} + T_{f}}{L_{krank} \cdot i \cdot \eta}")

    col_m2_1, col_m2_2 = st.columns(2)
    col_m2_1.metric("Dengesiz Tork (üst sınır)", f"{tork_ust:.0f} Nm", f"Normal yükte {tork_nominal:.0f} Nm", delta_color="off")
    col_m2_1.metric("Operatör Torku", f"{insan_torku:.0f} Nm", f"{INSAN_KOL_KUVVETI_N:.0f} N × {KOL_UZUNLUGU_M} m krank", delta_color="off")
    col_m2_1.metric("Minimum Dişli Oranı", f"{minimum_oran:.2f} : 1")

    col_m2_2.metric("Seçilen Redüktör", ME2_REDUKTOR)
    col_m2_2.metric("Çıkış Torku", f"{cikis_torku:.0f} Nm", f"Tork payı {cikis_torku / gerekli_tork:.1f} kat")
    col_m2_2.metric("Gerekli El Kuvveti", f"{gerekli_kuvvet:.0f} N", f"Sınır {INSAN_KOL_KUVVETI_N:.0f} N", delta_color="off")
    st.caption(f"Yatak sürtünmesi {ME2_YATAK_SURTUNMESI_NM} N·m olarak eklendi. Dişli verimi %{ME2_DISLI_VERIMI*100:.0f} varsayımdır; sonsuz vidalı redüktörde katalog değeriyle doğrulanacaktır.")

# -----------------------------------------------------------
# SEKME 7: ME-3 TERMODİNAMİK
# -----------------------------------------------------------
with tab_me3:
    st.header("ME-3: Termodinamik ve Isı Transferi Analizi")
    st.markdown("Termofilik evrenin korunması için gövde ve iki uç kapaktan olan yüzey ısı kaybı (iç taşınım + AISI 304 çelik + poliüretan + dış doğal taşınım).")

    st.latex(r"R_{cyl} = \frac{1}{2\pi r_1 L h_{in}} + \frac{\ln(r_2/r_1)}{2\pi k_{steel} L} + \frac{\ln(r_3/r_2)}{2\pi k_{ins} L} + \frac{1}{2\pi r_3 L h_{out}}")
    st.latex(r"R_{cap} = \frac{1}{\pi r_1^2}\left(\frac{1}{h_{in}} + \frac{t_{cap}}{k_{steel}} + \frac{t_{ins}}{k_{ins}} + \frac{1}{h_{out}}\right)")
    st.latex(r"\dot{Q}_{loss} = \frac{T_{inner} - T_{ambient}}{R_{cyl}} + 2\,\frac{T_{inner} - T_{ambient}}{R_{cap}}")

    yalitim_mm = st.slider("Poliüretan yalıtım kalınlığı (mm)", 0, 100, SECILEN_YALITIM_MM, step=5)
    q_yalitimsiz = isi_kaybi_w(0)
    q_secili = isi_kaybi_w(yalitim_mm)

    col_m3_1, col_m3_2 = st.columns(2)
    col_m3_1.metric("Dış Ortam / İç Hedef", f"{DIS_ORTAM_SICAKLIK_C} °C / {HEDEF_IC_SICAKLIK_C} °C")
    col_m3_1.metric("Isı İletim Katsayısı (k)", f"{YALITIM_K_KATSAYISI} W/m·K")
    col_m3_2.metric("Yalıtımsız Isı Kaybı", f"{q_yalitimsiz:.1f} W")
    col_m3_2.metric(f"{yalitim_mm} mm Yalıtımla Isı Kaybı", f"{q_secili:.1f} W", f"-%{(1 - q_secili / q_yalitimsiz) * 100:.1f}", delta_color="inverse")

    kalinliklar = list(range(0, 105, 5))
    fig_isi = px.line(pd.DataFrame({"Yalıtım (mm)": kalinliklar, "Isı kaybı (W)": [isi_kaybi_w(t) for t in kalinliklar]}),
                      x="Yalıtım (mm)", y="Isı kaybı (W)", markers=True, height=300)
    st.plotly_chart(fig_isi, width="stretch")
    st.caption("Not: Gövde ve iki uç kapak dahildir (ME-3 güncel modeli). Hava ve buharlaşma kaybı, mil ve kapı köprüleri bu grafikte yoktur.")
