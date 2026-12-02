// OTOMATİK ÜRETİLDİ — elle düzenleme. Yeniden üret: npm run api:types
// Kaynak: FastAPI Denk Satınalma Raporlama 1.0.0
export interface paths {
    "/api/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Login */
        post: operations["login_api_auth_login_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/change-password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Change Password */
        post: operations["change_password_api_auth_change_password_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Logout */
        post: operations["logout_api_auth_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Me
         * @description `tum_firmalar` + `firmalar`: arayüzün firma filtresi listesi (yalnız izinli firmalar).
         *     Şifresini değiştirmesi gereken hesap firma adı da görmez (kırmızı çizgi 4).
         *     `?yokla=1` ve oturum yok → {"girisli": false} (bkz. _me_oturumu).
         */
        get: operations["me_api_auth_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/veri-yetkisi/alanlar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Veri Yetkisi Alanlari
         * @description Kural konabilecek alanlar (değeri olan sipariş metin alanları + sipariş serbest alanları) ve değerleri
         *     (tüm veri — yönetici kapsamı; sözlük adıyla). Değeri olmayan alan listelenmez.
         */
        get: operations["veri_yetkisi_alanlari_api_auth_veri_yetkisi_alanlar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Users */
        get: operations["list_users_api_auth_users_get"];
        put?: never;
        /** Create User */
        post: operations["create_user_api_auth_users_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/users/{uid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Update User */
        put: operations["update_user_api_auth_users__uid__put"];
        post?: never;
        /** Delete User */
        delete: operations["delete_user_api_auth_users__uid__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/users/satinalmaci-adlari": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Satinalmaci Adlari Listesi
         * @description Ayarlar › Kullanıcılar düzenleyicisinin ad listesi (yalnız yönetici; kişi izninden bağımsız — editör için):
         *     dökümdeki satınalmacı adları (süzgeçle AYNI ifade: filters @satinalmaci = ekip/hesap.BUYER_SQL + boşluk kırpma),
         *     sipariş sayısı (firma/yıl kapsamı; alan süzgeçleri uygulanmaz) ve bağlı kullanıcı (varsa).
         */
        get: operations["satinalmaci_adlari_listesi_api_users_satinalmaci_adlari_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/ekranlar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Ekran Katalogu
         * @description Ekran kataloğu (menü + profil düzenleyici). Sunucudan gelir; yeni ekran eklenince listeye girer.
         *     Tur 36-E: gizli ekran (YP.GIZLI_EKRANLAR — Yönetici Göstergeleri) yalnız Yönetici'nin ve ekranı açık profilin
         *     kataloğunda yer alır; diğerleri onun varlığını katalogdan öğrenmez (menüde de yok).
         */
        get: operations["ekran_katalogu_api_auth_ekranlar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/profiller": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Profil Listesi
         * @description Tüm profiller (yerleşikler önce). Özel kapsam profilleri `tur='ozel'` ile döner (arayüz ayrı gösterir).
         */
        get: operations["profil_listesi_api_auth_profiller_get"];
        put?: never;
        /** Profil Olustur */
        post: operations["profil_olustur_api_auth_profiller_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/profiller/{pid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Profil Getir */
        get: operations["profil_getir_api_auth_profiller__pid__get"];
        /** Profil Duzenle */
        put: operations["profil_duzenle_api_auth_profiller__pid__put"];
        post?: never;
        /** Profil Sil */
        delete: operations["profil_sil_api_auth_profiller__pid__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/profiller/{pid}/kopyala": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Profil Kopyala
         * @description Kopya her zaman adlı (düzenlenebilir) profildir; yönetim ekranlarını ve gizli ekranları (Yönetici
         *     Göstergeleri) taşımaz — gizli ekran yalnız açıkça açılırsa gelir (YP.kopya_ekranlari, Tur 36-E2).
         */
        post: operations["profil_kopyala_api_auth_profiller__pid__kopyala_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/users/{uid}/profil": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Kullaniciya Ata
         * @description Kullanıcıya TEK profil. Rol profilden türer (Yönetici ⇔ admin). Son aktif yönetici Yönetici profilinden
         *     çıkarılamaz (409); kendi hesabını Yönetici'den çıkaramazsın (400). Eski özel kapsam yetim kalırsa silinir.
         */
        put: operations["kullaniciya_ata_api_auth_users__uid__profil_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/users/{uid}/ozel-kapsam/profil-yap": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Ozel Kapsami Profil Yap
         * @description Mesaj 22 "Özel kapsam → Profil olarak kaydet": kullanıcının özel kapsamı adlı profile döner (kullanıcı onda
         *     kalır; başka kullanıcılara da atanabilir). Kapsam ve ekranlar DEĞİŞMEZ.
         */
        post: operations["ozel_kapsami_profil_yap_api_auth_users__uid__ozel_kapsam_profil_yap_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/profiller/kapsam-onizleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Kapsam Onizleme
         * @description Kaydetmeden: 'Bu profildeki kullanıcı: N sipariş · firma adları · sipariş tipleri · ek kurallar · M ekran'.
         *     Sayılar GERÇEK veri uçlarının gölge görünümleriyle (aynı kapsam mekanizması). `tip_sayilari`: firma + ek kural
         *     kapsamında her sipariş tipinin kayıt adedi (sipariş tipi seçiminden bağımsız — seçici listesi).
         */
        post: operations["kapsam_onizleme_api_auth_profiller_kapsam_onizleme_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/profil-onizle": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Profil Onizle
         * @description Yönetici kendi oturumunda bir profili 'o profildeki kullanıcı gibi' görür: kapsam + ekranlar o profilin; yalnız
         *     GET; yazma uçları 403 (onizleme:true); yönetim uçları 403. Çıkış: POST /profil-onizle/cik (ya da oturum kapatma).
         */
        post: operations["profil_onizle_api_auth_profil_onizle_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/kullanici-onizle": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Kullanici Onizle
         * @description Tur 60-B "Gözüyle bak" (kişi): yönetici kendi oturumunda bir KULLANICININ gözüyle bakar — etkin yetki o kişinin
         *     (profil + firma kapsamı + sipariş kapsamı "yalnız kendi" ise onun ERP satınalmacı adları + ad gizleme). Profil
         *     önizlemesiyle aynı kurallar: yalnız GET; yazma uçları 403 (onizleme:true); yönetim uçları 403. Çıkış:
         *     POST /profil-onizle/cik (ya da oturum kapatma). Pasif kişi de önizlenebilir (yeniden açmadan önce bakmak için).
         */
        post: operations["kullanici_onizle_api_auth_kullanici_onizle_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/profil-onizle/cik": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Profil Onizleme Cik
         * @description Önizlemedeki yönetici oturumu (get_current_user DEĞİL: önizleme GET dışını kapatır). Yönetici olmayana 403.
         *     Profil ve kişi önizlemesinin ortak çıkışı (Tur 60-B).
         */
        post: operations["profil_onizleme_cik_api_auth_profil_onizle_cik_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/kurulum": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Kurulum Durumu */
        get: operations["kurulum_durumu_api_auth_kurulum_get"];
        put?: never;
        /** Kurulum Yap */
        post: operations["kurulum_yap_api_auth_kurulum_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/auth/ornek-veri": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Ornek Veri Yukle */
        post: operations["ornek_veri_yukle_api_auth_ornek_veri_post"];
        /** Ornek Veri Sil */
        delete: operations["ornek_veri_sil_api_auth_ornek_veri_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Orders */
        get: operations["list_orders_api_orders__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/types/list": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Order Types
         * @description Veritabanındaki tüm benzersiz sipariş tiplerini döner.
         */
        get: operations["list_order_types_api_orders_types_list_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Order Items
         * @description Kalem düzeyi liste + fiyat sapması (kalemin birim fiyatı, aynı ürün + para birimi + ölçü birimi
         *     ortalamasına göre %). Süzgeçli, sayfalı; `totals` sayfadan bağımsız TAM toplamdır ve para birimi
         *     başına ayrıdır (döviz tutarları toplanmaz; TL karşılığı ayrıca kur çevrimli).
         */
        get: operations["list_order_items_api_orders_items_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/{order_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Order */
        get: operations["get_order_api_orders__order_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/{order_id}/process": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Order Process
         * @description Sipariş süreç zinciri: Talep → Onay → Teslim → Fatura.
         */
        get: operations["get_order_process_api_orders__order_id__process_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/{order_id}/tedarikci-gecmisi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Tedarikci Gecmisi
         * @description Tur 36-B (Mesaj 25 K4): sipariş çekmecesi › Tedarikçi geçmişi — aynı tedarikçinin DİĞER siparişleri, süreç
         *     ucunun `supplier_history` ilk 5'iyle AYNI koşul ve sıra (dönem tarihi, yeni önce), sayfalı + gerçek toplam.
         *     Görünmeyen sipariş var olmayanla aynı (404).
         */
        get: operations["get_tedarikci_gecmisi_api_orders__order_id__tedarikci_gecmisi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/{order_id}/teklif-karsilastirma": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Teklif Karsilastirma
         * @description Tur 30-B (Mesaj 20): siparişin teklifleri kalem × tedarikçi matrisi — TL karşılığı Tur 91 kur kuralıyla (sipariş günü kuru, yoksa denetimden geçen teklif kuru),
         *     kur durumu metrikler.kur_durumu (T30A); en düşük / sıra / seçilene göre SUNUCUDA (arayüz yeniden hesaplamaz).
         *     Kural metni `basis.kural` (services/analytics/teklif_karsilastirma.KURAL). Firma yetkisi gölge görünümden:
         *     yetkisiz siparişin yanıtı var olmayanınkiyle aynı (404). Sütun kuralı teklifleri gizliyorsa kapsam_disi.
         */
        get: operations["get_teklif_karsilastirma_api_orders__order_id__teklif_karsilastirma_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/{order_id}/onay-akisi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Onay Akisi
         * @description Tur 31-D: siparişin onay zinciri kademe kademe (Süreç sekmesi). Çözümleme TEK yerde
         *     (app/services/ekip/onay_zinciri); süre/istisna burada, arayüz hesaplamaz. Kişi izninden bağımsız (karar:
         *     sipariş ekranında onaycı adı görünür); firma yetkisi gölge görünümden — yetkisiz sipariş var olmayanla aynı (404).
         */
        get: operations["get_onay_akisi_api_orders__order_id__onay_akisi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/export/csv": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Orders Csv
         * @description Siparişleri CSV formatında indir — liste ucuyla AYNI filtre (orders_where) ve sıralama;
         *     metin hücreleri Excel dışa aktarmanın formül enjeksiyonu kalkanından geçer.
         */
        get: operations["export_orders_csv_api_orders_export_csv_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/orders/stats/overview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Orders Overview
         * @description Genel bakış — tutarlar KUR ÇEVRİMLİ (TL; ortak kural metrikler.spend_sql). Kursuz döviz kalem tutara
         *     girmez, `basis.missing_rate_items` ile sayılır. Tur 35-B: `company_id` ortak süzgeçten (po_filter; firma yetkisi
         *     ayrıca her zaman uygulanır) — eskiden yok sayılıyordu.
         */
        get: operations["orders_overview_api_orders_stats_overview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Suppliers
         * @description Tedarikçi listesi (Tur 4 M1): `total_spend` KUR ÇEVRİMLİ (TL; kursuz satır girmez, sayısı
         *     `missing_rate_items`); sayfa satırlarına pay %, segment, 6 ay eğilimi ve risk sayaçları eklenir.
         *     `sekme=stratejik|tek_kaynakli` sunucu tarafı süzgeçtir. Firma/yıl + alan süzgeci (Tur 5 E2a): seçiliyse
         *     liste yalnız süzgece uyan siparişi olan tedarikçileri, tutar/sayı/pay/eğilim/risk yalnız o siparişlerden.
         */
        get: operations["list_suppliers_api_suppliers__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/{supplier_id}/urunler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Supplier Urunler
         * @description Tur 35-D — tedarikçi çekmecesi Ürünler sekmesinin sayfalı ucu (sessiz kesme yok): çekmeceyle AYNI süzgeç
         *     (siparis_suzgeci; firma yetkisi bağlantının gölge görünümlerinde). `total` = kapsamdaki tüm ürün sayısı.
         */
        get: operations["supplier_urunler_api_suppliers__supplier_id__urunler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/{supplier_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Supplier
         * @description Tedarikçi çekmecesi. Tur 22-D: `year`/`company_id` verilirse tutar, sayı, ürün, süre, firma kırılımı ve aylık
         *     eğilim TEDARİKÇİ LİSTESİYLE AYNI süzgeçten (siparis_suzgeci = po_filter; firma yetkisi dahil) — çekmece kapsam
         *     çipiyle sayı çelişmez. Cari bakiye anlık durumdur: firma kapsamı uygulanır, yıl uygulanmaz (basis.kapsam).
         *     Parametre yoksa tüm dönem (geri uyum).
         */
        get: operations["get_supplier_api_suppliers__supplier_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/{supplier_id}/scorecard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Supplier Scorecard
         * @description Tek tedarikçinin 5 boyutlu karnesi — /api/analytics/supplier-scorecard ile AYNI hesap
         *     (app.services.analytics.karne; hız ölçeği ve veri tarihi aynı kapsamdan). Veri yok = null + neden.
         *     Tek siparişli tedarikçi de döner (`eligible=false`, `rank=null`).
         */
        get: operations["supplier_scorecard_api_suppliers__supplier_id__scorecard_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/{supplier_id}/quotes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Supplier Quotes
         * @description Tur 79-B · tedarikçinin TEKLİF SATIRLARI (grup değil): talep nosuz ve kapsam dışı evrak dahil, tarih yeni→eski, sayfalı.
         *     Durum: Kazandı / Kaybetti / Karar yok (kazanan kuralı teklif karşılaştırmasıyla aynı). `/teklifler` grup ucu ayrı kalır.
         */
        get: operations["supplier_quotes_api_suppliers__supplier_id__quotes_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/{supplier_id}/teklifler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Supplier Teklifler
         * @description M3 · tedarikçinin teklif grupları (firma + talep no + ürün): tarih · ürün · bu tedarikçinin fiyatı · kazanan fiyat ·
         *     fark % · rakip · sıra · sonuç. Sayaçlar ve kazanma oranı SÜZGEÇSİZ (sonuç sekmesinden bağımsız) aynı satırlardan;
         *     `sonuc` yalnız listeyi süzer. Sayfalama ve sıralama sunucuda. Elendi nedeni iddia edilmez ("bilinmiyor").
         */
        get: operations["supplier_teklifler_api_suppliers__supplier_id__teklifler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/{supplier_id}/fiyat-endeksi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Supplier Fiyat Endeksi
         * @description M4 · tedarikçi fiyat değişimi: aylık sepet zincir endeksi (tutar ağırlıklı, en az 3 ürün çifti, eksik ay null)
         *     + aynı ürünlerde grup endeksi (analiz_ekranlari.sepet_endeksi).
         */
        get: operations["supplier_fiyat_endeksi_api_suppliers__supplier_id__fiyat_endeksi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/suppliers/{supplier_id}/zenginlik": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Supplier Zenginlik
         * @description M5 · elenme farkı dağılımı, kardeş firmaya farklı fiyat, teklif → sipariş fiyat sadakati, cüzdan payı. Veri
         *     yetmeyen blok `durum` (hesaplanamaz / kilitli + katalog anahtarı / kapsam_disi) döner — 0 değil.
         */
        get: operations["supplier_zenginlik_api_suppliers__supplier_id__zenginlik_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/companies": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Companies
         * @description Firma listesi + sipariş sayısı/harcama. Tur 22-D: `year`/`company_id` verilirse sayılar o kapsamdan (po_filter,
         *     siparişin JOIN koşulunda — kapsam dışı firma satırı kalır, sayısı 0/null); parametre yoksa tüm dönem (geri uyum).
         */
        get: operations["list_companies_api_analytics_companies_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/tesisler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Tesisler
         * @description Tesis listesi + kapsamdaki sipariş/kalem/harcama. Kimlik `tesis_id`; etiket firma koduyla (`tesis_etiket_sql`), çıplak
         *     tesis kodu kimlik değildir. Sayılar iç sorguda tesis başına toplanır: `tesisler` üstüne LEFT JOIN + süzgeç, kapsamda
         *     kalemi olmayan tesisi düşürürdü. Kapı kapalıyken liste boş, `boyut_acik` false; yine de 200 + dayanak.
         */
        get: operations["list_tesisler_api_analytics_tesisler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/kpis": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Kpis */
        get: operations["get_kpis_api_analytics_kpis_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/nakliye": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Nakliye
         * @description Veri girişi (Mesaj 29 §2.4): nakliye harcaması tedarikçi / firma / kategori, mal tutarına oran, eğilim, ayrı
         *     nakliyesi görünmeyen tedarikçiler ("dahil olabilir, bilinmiyor"). Nakliye kalemi = Ayarlar kuralı (yoksa kural
         *     tanımlı değil, 0 TL değil). Kapsam: po_filter (firma yetkisi + yıl/firma + alan süzgeçleri, kalem düzeyi).
         */
        get: operations["nakliye_api_analytics_nakliye_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/monthly-trend": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Monthly Trend */
        get: operations["monthly_trend_api_analytics_monthly_trend_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/pareto": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Pareto */
        get: operations["pareto_api_analytics_pareto_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/kraljic": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Kraljic */
        get: operations["kraljic_api_analytics_kraljic_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/supplier-scorecard": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Supplier Scorecard All
         * @description 5 boyutlu karne — TÜM (≥2 siparişli) tedarikçiler (Tur 4 M1b; eski LIMIT 150 kalktı). Hesap
         *     `app.services.analytics.karne` (tek tedarikçi ucu ile aynı). Veri yok = null + neden (varsayılan puan yok).
         */
        get: operations["supplier_scorecard_all_api_analytics_supplier_scorecard_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/supplier-spend": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Supplier Spend */
        get: operations["supplier_spend_api_analytics_supplier_spend_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/sankey": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Sankey */
        get: operations["sankey_api_analytics_sankey_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/lead-time": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Lead Time */
        get: operations["lead_time_api_analytics_lead_time_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/three-way-match/{order_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Three Way Match */
        get: operations["three_way_match_api_analytics_three_way_match__order_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/risk": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Risk Analysis
         * @description Risk listeleri (Tur 4 M1). Üç liste de yıl/firma süzgecine uyar, her biri toplam sayı + toplam
         *     tutar (`totals`) ve `limit`/`offset` ile sayfalı satır döner; satırlarda sipariş/tedarikçi/ürün
         *     KİMLİĞİ var. Gün sayımı `now()` değil VERİ TARİHİNE göre (app.services.analytics.metrikler).
         */
        get: operations["risk_analysis_api_analytics_risk_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/supplier-segments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Supplier Segments */
        get: operations["supplier_segments_api_analytics_supplier_segments_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/payments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Payment Analysis */
        get: operations["payment_analysis_api_analytics_payments_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/activity-feed": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Activity Feed
         * @description Son eklenen siparişler + kritik uyarılar.
         */
        get: operations["activity_feed_api_analytics_activity_feed_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/firm-discipline": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Firm Discipline
         * @description Firma disiplini: bekleyen kalemlerin yaş kovaları VERİ TARİHİNE göre (Tur 4 M1b; ref_date_firma:
         *     firma süzgecine uyar, yıl süzgecine uymaz). Bekleyen = ortak açık kalem tanımı (metrikler.ACIK_KALEM, Tur 47 A:
         *     stok girişi boş ya da 'Kısmen'; iptal/kapanmış değil).
         */
        get: operations["firm_discipline_api_analytics_firm_discipline_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/requestor-activity": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Requestor Activity */
        get: operations["requestor_activity_api_analytics_requestor_activity_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/veri-tazeligi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Veri Tazeligi
         * @description Tur 74 (karar 2026-10-22): gecikme ve termin hesapları VERİ TARİHİNE göre kalır (gelmiş ama raporda henüz
         *     görünmeyen mal gecikmiş sayılmaz); veri eskiyse bunu söyleyen şerit için veri tarihi ↔ bugün farkı. Veri tarihi açık
         *     sipariş termin hesaplarıyla AYNI kaynaktan (`M.ref_date_firma`: firma süzgeci + yetki, yıl süzgeci yok). Eşik Ayarlar
         *     `veri_eski_gun` (0 = kapalı). `eski` = gün farkı eşiği AŞARSA; veri yoksa ya da tarih ileri ise False.
         */
        get: operations["veri_tazeligi_api_analytics_veri_tazeligi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/approval-process": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Approval Process
         * @description Onay süreci analizi:
         *     - Onaycı leaderboard: kim kaç sipariş onayladı, ortalama kaç günde
         *     - Aşama dağılımı: 1/2/3/4+ onaycılı sipariş yüzdesi
         *     - Talep→1.onay ortalama süresi
         */
        get: operations["approval_process_api_analytics_approval_process_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/uyum": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Surec Uyum
         * @description Süreç ve uyum sekmesi: teklifsiz bantlar, eşik üstü onay kaydı boş, yer tutucu onay (≥2100), bölünmüş sipariş
         *     (onay sınırı Ayarlar'dan), onay hızı (medyan), talep eden etkinliği, talep dökümü kilidi. Kural: uyum.py.
         */
        get: operations["surec_uyum_api_analytics_uyum_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/risky-suppliers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Risky Suppliers
         * @description Erken faturalama: fatura var ama mal gelmemiş.
         *     Geç faturalama: mal geldi ama fatura yok ve stok girişinden bu yana VERİ TARİHİNE göre eşikten
         *     (varsayılan 30 gün, ayar `analiz_gec_fatura_esik_gun`) fazla geçmiş. Tur 4 M1: eski sorguda eşik yoktu.
         */
        get: operations["risky_suppliers_api_analytics_risky_suppliers_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/lead-time-karne": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Lead Time Karne
         * @description Talep→Sipariş (talep → sipariş tarihi), Onay→Stok, Onay→Fatura faz karnesi (Tur 47 A: başlangıç = onay ?? sipariş).
         */
        get: operations["lead_time_karne_api_analytics_lead_time_karne_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/stock-delay": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Stock Delay
         * @description Fatura hızlı geldi ama mal geç — 'riskli faturalama' tespiti.
         */
        get: operations["stock_delay_api_analytics_stock_delay_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/category-spend": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Category Spend */
        get: operations["category_spend_api_analytics_category_spend_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/product/{product_id}/siparisler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Product Siparisler
         * @description Tur 35-D — ürün çekmecesi › Siparişler sekmesinin sayfalı ucu (sessiz kesme yok): ürün çekmecesiyle AYNI süzgeç
         *     (po_filter; firma yetkisi bağlantının gölge görünümlerinde) ve AYNI sıra (dönem tarihi azalan; eşitlikte kalem
         *     kimliği azalan — sayfalar kararlı). `total` = kapsamdaki tüm sipariş kalemi.
         *     Tur 40 R2: `bas`/`bit` (Ürünler tarih aralığı) — çekmeceyle aynı kural (aralık yıl yerine geçer).
         */
        get: operations["product_siparisler_api_analytics_product__product_id__siparisler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/product/{product_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Product Detail
         * @description Tek ürün için: tedarikçi karşılaştırması, sipariş listesi, ABC sınıfı (fiyat geçmişi: /api/products/{id}/fiyat-gecmisi).
         *     Tur 22-D: `year`/`company_id` verilirse tüm bloklar (ABC dahil) ürün listesiyle AYNI süzgeçten (po_filter; firma
         *     yetkisi dahil) — çekmece kapsam çipiyle sayı çelişmez. Parametre yoksa tüm dönem (geri uyum).
         *     Tur 40 R2: `bas`/`bit` — Ürünler'in tarih aralığı (filters.DONEM_KURALI: aralık yıl YERİNE geçer); çekmece satırla
         *     AYNI kalem kümesinden hesaplar (satır tutarı = çekmece tutarı). Geçersiz aralık 400 (aralik_coz).
         */
        get: operations["product_detail_api_analytics_product__product_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/breakdown": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Breakdown */
        get: operations["breakdown_api_analytics_breakdown_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/teslim-sozu": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Teslim Sozu
         * @description Söz verilen (termin − onay) ile gerçekleşen (stok giriş − onay) teslim süresi, kırılım başına
         *     (app.services.analytics.teslim_sozu). İptal kalem hariç; açık kalem veri tarihine göre ayrı sayılır.
         */
        get: operations["teslim_sozu_api_analytics_teslim_sozu_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/parcali-alim": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Parcali Alim
         * @description Parçalı alım: aynı tedarikçiden aynı ürün, `gun` günlük pencerede en az `en_az` sipariş (tanım TEK yerde:
         *     app.services.analytics.parcali_alim). Birim bazında; farklı birim toplanmaz; iptal kalem hariç.
         */
        get: operations["parcali_alim_api_analytics_parcali_alim_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/teslim-durumu": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Teslim Durumu
         * @description Tur 48-R: teslim durumu dağılımı (tam / eksik / fazla / teslim edilmedi / sürüyor) tedarikçi ve ay başına
         *     (app.services.analytics.teslim_durumu — sınıflar metriklerin tek tanımlarından). İptal kalem hariç.
         */
        get: operations["teslim_durumu_api_analytics_teslim_durumu_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analytics/siparis-aliskanligi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Siparis Aliskanligi
         * @description Tur 48-R: sipariş alışkanlığı — ürün (× tedarikçi) başına sipariş sayısı, medyan sipariş aralığı, miktar, son ve
         *     beklenen sonraki sipariş, en sık gün/ay (tanım TEK yerde: app.services.analytics.siparis_aliskanligi). Az veri = null.
         */
        get: operations["siparis_aliskanligi_api_analytics_siparis_aliskanligi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Preview
         * @description Dosyayı okuyup başlıkları + ilk 5 satırı döner (mapping wizard için).
         *     Çok sayfalı Excel: `sheets` sayfa listesi, `sheet` okunan sayfa (Form `sheet` ile seçilir; her sayfa ayrı tanınır).
         *     Tur 14D `dosya` (K1): başlık satırı / iki satırlı başlık / ayıklanan toplam-alt bilgi satırları / kontrol toplamı
         *     ÖNERİSİ + `parametreler` (uygulamaya geri gönderilir: header_row, baslik_satir_sayisi, ayikla_json).
         *     otomatik_baslik=true: öneri bu önizlemeye uygulanır (`dosya.uygulandi`); false: bugünkü kesim (1. satır başlık).
         *     header_row (0 tabanlı, Tur 15C "Başlık satırını değiştir"): kullanıcının seçtiği satır başlık olur, ayıklama ona göre
         *     yeniden hesaplanır ve uygulanır (`dosya.elle` true, `dosya.oneri_satiri` motorun önerisi).
         *     baslik_yok (Tur 16D "İlk satır: başlık / veri"): true = başlık satırı yok, 1. satır KAYIT, sütunlar 'Sütun 1…N';
         *     false = başlıklı; boş = otomatik_baslik açıkken K1 kararı (`dosya.baslik_var` false ise başlıksız; null → arayüz
         *     sorar). Başlıksızda `dosya.parametreler.baslik_yok` true — uygulamaya aynen geri gönderilir.
         *     Tur 16F: yanıtta `yukleme_belirteci` — aynı dosyanın sonraki önizlemeleri (başlık kararı, sayfa) `file` yerine
         *     Form `yukleme` ile istenir; dosya yeniden yüklenmez, okunmaz. Belirteç yalnız yükleyen kullanıcıda geçerli,
         *     süreli (son erişimden 15 dk) ve bellek sınırlı; geçersizse 410 (dosyayı yeniden gönderin). Tanıma büyük dosyada
         *     tabakalı örnekle (`tanima.ornek`); büyük dosyada 'İlk satır' sorusunun öteki seçeneği yanıt sonrası önceden hesaplanır.
         */
        post: operations["preview_api_import_preview_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/yukleme/{belirtec}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Yukleme Kaldir
         * @description Tur 18F: içe aktarma sihirbazında dosya kaldırıldı / değiştirildi — önizleme belirteci (yükleme önbelleği) serbest
         *     bırakılır, dosya baytları ve ham satırlar bellekte beklemez. Yalnız yükleyen kullanıcı kaldırabilir; başkasının ya da
         *     olmayan / süresi dolmuş belirteç AYNI yanıtı alır (404) — varlık sızdırılmaz. Veri yazmaz.
         */
        delete: operations["yukleme_kaldir_api_import_yukleme__belirtec__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Apply
         * @description Mapping ile dosyayı parse edip veritabanına yazar.
         *     mapping_json: JSON string, örn. '{"order_no": 3, "supplier_name": 8, ...}'
         *     data_type: 'orders' | 'requisitions' | 'quotes' | 'ledger' (eski 'orders_sa' / 'orders_sd' → 'orders')
         *     mode: 'merge' (yeni kayıt ekle/güncelle) | 'replace' (mevcut veriyi sil, tümünü yaz)
         *     rates_json: JSON string, örn. '{"USD": 44.5, "EUR": 52.0}' — kur sütunu eksik satırlar için
         *     store_unmapped: eşlenmeyen dolu sütunlar serbest alan olarak saklanır (varsayılan true)
         *     sheet: çok sayfalı Excel'de okunacak sayfa (boş: etkin sayfa)
         *     Tur 14D (önizlemenin `dosya.parametreler`i geri gönderilir): baslik_satir_sayisi 2 = iki satırlı başlık ·
         *     ayikla_json '[41, 42]' tabloya girmeyecek toplam/alt bilgi satırları (0 tabanlı ham satır) — yanıtta
         *     `kontrol_toplami` (kayıtların toplamı ↔ dosyanın toplam satırı; eşit değilse `uyari`) ·
         *     sablon_id: gerçek uygulamada o profilin imzası (K2) bu dosyanın başlıklarıyla güncellenir ·
         *     reddedilen_json '{"alan": sütun}' önerilip kullanıcının kabul etmediği eşlemeler (K8 olumsuz). Gerçek uygulamada
         *     eşlenen başlıklar K8 olumlu olarak öğrenilir; yanıtta `ogrenilen: {olumlu, olumsuz}`.
         *     Tur 14G K9: yanıtta `kapi` {onceki_run_id, olculer[], uyarilar[{olcu, onceki, simdi, oran, metin}], metin} —
         *     aynı profilin (sablon_id; yoksa karşılaştırma yok) önceki başarılı yüklemesiyle karşılaştırma + kontrol toplamı.
         *     Gerçek uygulamada uyarı varken `gerekce` zorunlu (boşsa 400, hiçbir şey yazılmaz); gerekçe yönetim denetimine.
         *     Tur 17A H3: mode=replace gerçek uygulamada `replace_onay=true` zorunlu (yoksa 400, hiçbir şey başlamaz).
         *     Gerçek içe aktarmadan sonra ürün kategorileri veriden yeniden hesaplanır (elle atamalar korunur).
         *     Her çağrı (kuru çalıştırma dahil) yükleme kaydına (import_runs) düşer.
         *     Tur 16D baslik_yok (ya da header_row = -1): başlık satırı yok — 1. satır KAYIT olarak yazılır; okuma parametresi
         *     yükleme kaydına girer (yeniden eşleme aynı kesimle okur). Öğrenme (K8) düzen + sütun konumu anahtarıyla, profil
         *     imzası (K2) sütun sayısı + tip dizisiyle.
         */
        post: operations["apply_api_import_apply_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paste/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Paste Preview
         * @description Yapıştırılan metin → başlıklar + ilk 5 satır + eşleme önerisi + tür önerisi (tam kayıt / zenginleştirme).
         *     Hiçbir şey yazmaz, yükleme kaydı DÜŞMEZ.
         */
        post: operations["paste_preview_api_import_paste_preview_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paste/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Paste Apply
         * @description Tam kayıt yapıştırması — dosya içe aktarmasıyla AYNI hat (_hat): dry_run, kalite, yedek, kategori,
         *     yükleme kaydı (kaynak_tur='pano').
         */
        post: operations["paste_apply_api_import_paste_apply_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/enrich/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Enrich Preview
         * @description Zenginleştirme önizlemesi: işlem içinde yazar, kategorileri yeniden hesaplar, kapsamı ölçer ve
         *     GERİ ALIR. Veri ve yükleme kaydı yazılmaz.
         */
        post: operations["enrich_preview_api_import_enrich_preview_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/enrich/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Enrich Apply
         * @description Zenginleştirmeyi uygular: yedek → yaz → kategori (ürün grubu geldiyse, aynı işlemde) → yükleme kaydı.
         *     Siparişlerin şema sütunlarına / tutarlara dokunmaz. dry_run: veri yazılmaz, yükleme kaydı yazılır.
         */
        post: operations["enrich_apply_api_import_enrich_apply_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Runs
         * @description Yükleme kaydı — en yeni önce, sayfalı. Süzgeç (T11G): tur (data_type), kullanici, baslangic/bitis
         *     (YYYY-MM-DD, dahil). Her kayıtta `elle_duzeltilecek` (T11G): yeniden eşlemenin temizlemediği ve değeri hâlâ
         *     duran kayıt sayısı; ayrıntı `temizlenmedi`.
         */
        get: operations["runs_api_import_runs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Run Detay
         * @description Tek yükleme kaydı: özet + esleme (uygulama parametreleri) + dosya_var + yeniden_eslenebilir/engel
         *     + basliklar (saklanan dosyanın sütun başlıkları; yeniden eşlenemiyorsa null) + kalan_satir (Tur 20-D: damgayı hâlâ
         *     taşıyan veri satırı). `ozet=true`: saklı dosya okunmaz, basliklar null (paket sonucunun durum sorgusu).
         */
        get: operations["run_detay_api_import_runs__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/runs/{run_id}/yeniler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Run Yenileri
         * @description Tur 36-D2: bu yüklemede İLK kez görülen kayıtlar (`tur=kayit`) ya da tedarikçiler (`tur=tedarikci`), sayfalı.
         *     Yetki: yükleme geçmişiyle aynı (yönetici + iceri_aktar ekranı) ve firma kapsamı (yetkisiz firmanın kaydı/tedarikçisi
         *     ne listede ne sayıda). Tanım `tanim`da.
         */
        get: operations["run_yenileri_api_import_runs__run_id__yeniler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/runs/{run_id}/yeniden-esle": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Yeniden Esle
         * @description Saklanan dosyayı YENİ eşlemeyle içe aktarma hattından (apply_mapping) yeniden geçirir — birleştirme modu.
         *     Yalnız bu yüklemenin yazdığı (damgasını taşıyan) satırlar yazılır; sonraki yüklemenin değiştirdiği satıra
         *     dokunulmaz (`yeniden_esleme.dokunulmayan_satir`), satır eklenmez. Tanınan sütun ve sipariş kalemi bu yüklemenin
         *     satırında yeniden yazılır; teklif grubu bütünüyle bu yüklemenin ise silinip yeniden yazılır (T11E). Başlık/talep/
         *     cari/ürün serbest alanı TEMİZLENMEZ — `yeniden_esleme.temizlenmedi` kayıt sayısıyla söyler. Anahtar sütunu
         *     değişemez (422). Eşzamanlı ikinci yeniden eşleme sırasını bekler, ilki yazdıysa 409 alır.
         *     dry_run (varsayılan true): alan başına fark (`yeniden_esleme.fark`: degisecek/bosalacak/dolacak), veri yazılmaz.
         *     Gerçek: önce yedek → uygula → yeni yükleme kaydı (kaynak_tur='yeniden_esleme', onceki_run_id).
         */
        post: operations["yeniden_esle_api_import_runs__run_id__yeniden_esle_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/data-types": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Data Types
         * @description Desteklenen veri türleri ve beklenen alanlar.
         */
        get: operations["get_data_types_api_import_data_types_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/template/{data_type}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Download Template
         * @description Seçili veri türü için sade boş Excel şablonu (yalnız analizin okuduğu sütunlar; eski orders_sa/sd → orders).
         *
         *     T11B (KAPI): şablonda YALNIZ başlık satırı vardır — veri 2. satırdan başlar. Eskiden 2. satıra yazılan
         *     "ZORUNLU/opsiyonel" notu veri sayılıyor ve "ZORUNLU" adlı sipariş/firma açıyordu (DENETIM-T11 B3). Zorunluluk artık
         *     başlık hücresinin biçiminde (kalın + renkli dolgu) ve hücre notunda; ayrıntı İKİNCİ sayfada ("Açıklama"). Veri
         *     sayfası ilk ve etkin sayfadır (içe aktarma sayfa seçilmezse etkin sayfayı okur).
         */
        get: operations["download_template_api_import_template__data_type__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/ogrenilen": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Ogrenilen Listele
         * @description Öğrenilen başlık → alan kayıtları (olumlu 1 = onaylandı, 0 = reddedildi / o alana önerilmez).
         */
        get: operations["ogrenilen_listele_api_import_ogrenilen_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/ogrenilen/{kayit_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Ogrenilen Sil
         * @description Yanlış öğrenilen kaydı siler (sonraki önizlemede tanıma bu başlığı yeniden sözlük/içerikle değerlendirir).
         */
        delete: operations["ogrenilen_sil_api_import_ogrenilen__kayit_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Paket Olustur
         * @description Yeni yükleme paketi: seçilen dosyalar (xlsx/xls/csv, birden çok) → her sayfa ayrı kaynak → önizleme.
         *     Yanıt: {paket, dosyalar[], kaynaklar[{kaynak, dosya_id, dosya, sayfa, yukleme_belirteci, durum hazir|onay_bekler|
         *     atlandi|hata, nedenler[], satir, tur{veri_turu, etiket, puan, emin, fark, uymuyor, kanit[], adaylar[]},
         *     esleme{veri_turu, mapping, kaynagi oneri|profil, profil, eksik_zorunlu[], tam}, kapi, baslik}], sira[], ozet}.
         */
        post: operations["paket_olustur_api_import_paket_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket/{paket}/dosya": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Paket Dosya Ekle
         * @description Pakete dosya ekler (yanlış dosyayı değiştirmek: DELETE …/dosya/{id} + bu uç). Yanıt: paket önizlemesi.
         */
        post: operations["paket_dosya_ekle_api_import_paket__paket__dosya_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket/{paket}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Paket Getir
         * @description Paket önizlemesi. Tur 35C `ilerleme=true`: yalnız `{paket, ilerleme}` (önizleme hesaplanmaz — uygulama sürerken
         *     sık okunur): durum, islenen/toplam, şu an işlenen kaynak ve dosya, geçen saniye.
         */
        get: operations["paket_getir_api_import_paket__paket__get"];
        put?: never;
        post?: never;
        /**
         * Paket Temizle
         * @description Paketi (tüm dosyalar + belirteçler) bırakır.
         */
        delete: operations["paket_temizle_api_import_paket__paket__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket/{paket}/dosya/{dosya_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Paket Dosya Kaldir
         * @description Dosyayı tüm sayfalarıyla paketten çıkarır; yükleme belirteci ve bellekteki dosya hemen düşer.
         */
        delete: operations["paket_dosya_kaldir_api_import_paket__paket__dosya__dosya_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket/{paket}/kaynak/{kaynak_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Paket Kaynak Kaldir
         * @description Tek kaynağı (sayfayı) paketten çıkarır; o sayfanın bellekteki okuması ve önizleme sonuçları atılır. Dosyanın son
         *     kaynağıysa dosya da (belirteciyle) düşer.
         */
        delete: operations["paket_kaynak_kaldir_api_import_paket__paket__kaynak__kaynak_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket/{paket}/uygula": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Paket Uygula
         * @description Onaylanan kaynakları sipariş → talep → teklif → cari sırasıyla (tür içinde önce tümünü yaz, sonra ekle/güncelle;
         *     eşitlikte istek sırası — yanıtta `sira` + `sira_kurali`) uygular. Her kaynak
         *     /apply ile AYNI gövdeden geçer ve AYRI yükleme kaydıdır (kendi yedeği, denetim kaydı; esleme.paket işaretli).
         *     Ön denetim (hiçbir şey yazılmadan 400): kaynak yok / iki kez / okunamadı · geçersiz tür · replace onaysız ·
         *     eşlemede aralık dışı sütun · aynı tür + ortak firmaya birden çok replace (kuru çalıştırma dahil; `cakismalar`) ·
         *     kapı uyarılı kaynak gerekçesiz. Uygulama sırasında bir kaynak hata verirse sonrakiler YAPILMAZ; yanıt 200 döner
         *     ve `ok` false, `durum` yarim|hicbiri, `hata` {kaynak, http, mesaj}, uygulananlar `geri_alinabilir`de
         *     (Ayarlar → yüklemeyi geri al, run_id ile tek tek). Tamamı: `durum` tamam; uygulanan kaynaklardan biri 0 kayıt
         *     yazdıysa (eklenen + güncellenen = 0) `durum` tamam_uyarili (`ok` true), o kaynakta `uyari` metni, üstte
         *     `uyarilar` [{kaynak, metin}].
         *     Tur 21A: `turler[{veri_turu, mapping, kaynaklar?, cikar[], mode, gerekce, …, mukerrer_secim atla|guncelle|hepsi}]`
         *     — tür kararı türün sütunları uyan TÜM kaynaklarına yayılır (sütunları farklı kaynak katılmaz; açıkça istenirse 400);
         *     `kaynaklar[]` ile ayrıca gelen kaynak (ayrı eşleme) tür kararından düşer. Mükerrer planı yazma başlamadan, uygulama
         *     sırasıyla ve paketin başındaki veritabanına karşı çıkarılır (Tur 21D: aynı türde önce çalışan 'tümünü yaz'
         *     kaynağının sildiği firma kapsamındaki kayıtlar "veritabanında" sayılmaz — silinip atlanarak kaybolmaz); kaynak sonucunda `mukerrer_secim`, `mukerrer_atlandi`
         *     (seçimsiz eski çağrıda null), `mukerrer{dosyalar_arasi, veritabaninda, dosya_ici}`; üstte `turler[]` özeti.
         */
        post: operations["paket_uygula_api_import_paket__paket__uygula_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket-kayit/{kimlik}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Paket Kayit
         * @description Bir paket uygulamasının yükleme kayıtları (sırasıyla) — sonuç ekranı yenilenince ve tek tek geri almada.
         */
        get: operations["paket_kayit_api_import_paket_kayit__kimlik__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/import/paket-kayit/{kimlik}/geri-al": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Paket Tur Geri Al
         * @description Bir paket uygulamasında bir TÜRÜN tüm kaynaklarını tek çağrıda geri alır — her kaynak AYRI yükleme kaydı olarak,
         *     mevcut "yüklemeyi geri al" yoluyla (Ayarlar › Veri yönetimi: kendi yedeği + denetim kaydı + bayat sayım denetimi),
         *     en yeniden en eskiye. `uygula` false: deneme sayımı + `onay_metni` ("#12 #11 …") + `beklenen`. `uygula` true: onay
         *     metni ve beklenen sayım eşleşmezse HİÇBİR ŞEY geri alınmaz (400/409); bir kayıt hata verirse sonrakiler yapılmaz,
         *     yanıt hangisinde kaldığını söyler (`ok` false, `kayitlar[].durum` geri_alindi | hata | yapilmadi).
         */
        post: operations["paket_tur_geri_al_api_import_paket_kayit__kimlik__geri_al_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/yayin": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Yayin
         * @description Çalışan profil + denk.ini'de kayıtlı (yeniden başlatınca geçerli olacak) profil + internet şartları.
         */
        get: operations["get_yayin_api_settings_yayin_get"];
        /**
         * Put Yayin
         * @description denk.ini'ye yazar; YENİDEN BAŞLATINCA geçerli olur. `internet` seçimi şart listesi tam değilse
         *     KAYDEDİLMEZ — yanıt eksik maddeleri tek tek döner.
         */
        put: operations["put_yayin_api_settings_yayin_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/denetim": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Denetim
         * @description Denetim kaydı, en yeni önce. Filtre: eylem, kullanıcı adı, başarılı mı, tarih aralığı (YYYY-AA-GG, YEREL gün).
         *     Saat kuralı (Tur 17F): audit_log.ts SQLite datetime('now') = UTC saklanır, yükleme geçmişi (import_runs.ts) Python
         *     yerel saatiyle; ikisi de arayüzde yerel saatle gösterilir (web `fmtTs(x, 'utc' | 'yerel')`). Süzgeçteki gün de
         *     ekranda görülen yerel gündür → sınırlar SQLite 'utc' değiştiricisiyle UTC'ye çevrilip karşılaştırılır.
         */
        get: operations["get_denetim_api_settings_denetim_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/sozluk": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Sozluk
         * @description Kod sözlüğü. Yönetici: tüm kayıtlar + 'veride yok' + etiketsiz kodlar + eklenebilir alanlar. İzleyici:
         *     yalnız kendi kapsamında geçen kodların adı (etiketsiz liste ve sayı sızmaz).
         */
        get: operations["get_sozluk_api_settings_sozluk_get"];
        put?: never;
        /**
         * Put Sozluk
         * @description {field, code, label} — kaydı ekler ya da adını değiştirir (kod değişmez).
         */
        post: operations["put_sozluk_api_settings_sozluk_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/sozluk/sil": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Delete Sozluk
         * @description {field, code} — kaydı siler (kod veride kalır; yeniden ham kodla görünür). Kod '/' içerebildiği için
         *     yol parametresi değil gövde.
         */
        post: operations["delete_sozluk_api_settings_sozluk_sil_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/tesisler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Tesisler
         * @description Tesis listesi ve adları, sayfalı (`toplam`, `sayfa`, `boyut`). Satırlar yetki görünümünden: kapsam dışı tesis görünmez.
         *     `ozet`: sayfadan bağımsız üst şerit; kalem sayıları iptal dışı, atanmamış kalem hiçbir tesise girmez. Kapı kapalıyken de açılır.
         */
        get: operations["get_tesisler_api_settings_tesisler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/tesisler/{tesis_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Put Tesis
         * @description {ad_panel} — panel adını yazar; boş ya da null paneli temizler (döküm açıklaması ya da kod görünür).
         */
        put: operations["put_tesis_api_settings_tesisler__tesis_id__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/grup-vkn": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Grup Vkn
         * @description Sayfalı VKN listesi; her satırda eşleşen tedarikçi sayısı, `ozet`: sayfadan bağımsız tedarikçi sayıları.
         */
        get: operations["get_grup_vkn_api_settings_grup_vkn_get"];
        put?: never;
        /**
         * Post Grup Vkn
         * @description {vkn}: 10-11 hane rakam; geçersiz ya da tekrar 400. Eklenince eşleşen tedarikçiler `is_group_co=1`. Harcama toplamı değişmez.
         */
        post: operations["post_grup_vkn_api_settings_grup_vkn_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/grup-vkn/{vkn}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Delete Grup Vkn
         * @description Listeden çıkarır; eşleşen tedarikçilerin işareti kalkar. Listede yoksa 404.
         */
        delete: operations["delete_grup_vkn_api_settings_grup_vkn__vkn__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/birim-esleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Birim Esleme
         * @description Veride geçen ölçü birimleri (eşleme ÖNCESİ, BIRIM_KURALI ile normalleşmiş) + kalem/teklif sayısı + eşlemeler +
         *     olası eş önerileri. Yalnız yönetici (tüm veri).
         */
        get: operations["get_birim_esleme_api_settings_birim_esleme_get"];
        put?: never;
        /**
         * Put Birim Esleme
         * @description {birim, kanonik} — birimi kanonik birime bağlar (varsa hedefini değiştirir). Zincir yok: kanonik başka birime
         *     eşli olamaz, başka birimlerin kanoniği olan birim eşlenemez.
         */
        post: operations["put_birim_esleme_api_settings_birim_esleme_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/birim-esleme/sil": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Delete Birim Esleme
         * @description {birim} — eşlemeyi kaldırır; birim yeniden kendi adıyla ayrı hesaplanır.
         */
        post: operations["delete_birim_esleme_api_settings_birim_esleme_sil_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/nakliye/oneri": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Nakliye Oneri
         * @description Veri girişi (Mesaj 29 §2.6): nakliye kalemi kuralı ÖNERİSİ veriden (en sık nakliye/navlun/kargo adları ve kod son
         *     ekleri) + mevcut kural. Öneri kendiliğinden kural olmaz; kullanıcı PUT /nakliye/kural ile onaylar.
         */
        get: operations["nakliye_oneri_api_settings_nakliye_oneri_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/nakliye/onizle": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Nakliye Onizle
         * @description Mesaj 29 (m29b) — Ayarlar canlı önizleme: KAYDEDİLMEMİŞ kurallar (+ isteğe bağlı ± N gün) ile her kuralın
         *     eşleştirdiği kalem/sipariş/TL, örnek ürünler ('nakliye olmayabilir' işaretli) ve kesin/olası/bağlanamayan sınıfları.
         *     Hiçbir şey yazmaz; doğrulama PUT /nakliye/kural ile aynı.
         */
        post: operations["nakliye_onizle_api_settings_nakliye_onizle_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/nakliye/kural": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Nakliye Kural
         * @description Nakliye kalemi kuralı (settings.nakliye_kalem_kurali): [{tur: kod|ad|malzeme_grubu, deger}] — doğrulanır, boş
         *     liste = kural yok (hiçbir kalem nakliye sayılmaz).
         */
        put: operations["nakliye_kural_api_settings_nakliye_kural_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Settings */
        get: operations["get_settings_api_settings__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Set Setting */
        put: operations["set_setting_api_settings__key__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Templates */
        get: operations["list_templates_api_settings_templates_get"];
        put?: never;
        /** Save Template */
        post: operations["save_template_api_settings_templates_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/templates/{template_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Template */
        delete: operations["delete_template_api_settings_templates__template_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/veri/durum": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Veri Durum
         * @description Veri yönetimi ekranı: son yedek, firmalar, veri türleri, ilk yönetici, satır sayıları.
         */
        get: operations["veri_durum_api_settings_veri_durum_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/veri/sayim": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Veri Sayim
         * @description Deneme sayımı: işlem aynı motorla yürütülür, sayılır ve geri sarılır — hiçbir kayıt değişmez.
         */
        post: operations["veri_sayim_api_settings_veri_sayim_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/veri/uygula": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Veri Uygula
         * @description Uygula. Tur 15C: gövdedeki `ilerleme_anahtari` ile istek sürerken GET /veri/ilerleme okunur (tablo sırası +
         *     tablo başına işlenen satır; yarıda kesilirse `geri_sarildi`, hiçbir değişiklik kalmaz).
         */
        post: operations["veri_uygula_api_settings_veri_uygula_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/veri/ilerleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Veri Ilerleme
         * @description Süren silme/sıfırlamanın ilerlemesi (salt okur; veri içermez — tablo adı ve satır sayısı).
         *     Anahtar uygula isteğindeki `ilerleme_anahtari` ile eşleşmezse {"durum": "yok"}.
         */
        get: operations["veri_ilerleme_api_settings_veri_ilerleme_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/veri/sifirlama": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Veri Sifirlama
         * @description Son 'tüm veriyi sıfırla / fabrika ayarları' kaydı (boş Özet: kim, ne zaman, hangi yedekten dönülür).
         *     Veri içermez; yalnız işlem bilgisi.
         */
        get: operations["veri_sifirlama_api_settings_veri_sifirlama_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/anahtar-cakisma": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Anahtar Cakisma
         * @description T13K: numarası temizlenince başka (daha küçük kimlikli) kayda düşen, bu yüzden ANAHTARSIZ bırakılan eski
         *     kayıtlar (silinmez/birleştirilmez). Salt okur: `settings.anahtar_cakisma` özeti + kayıt listesi (tür, ham numara,
         *     firma, anahtarı taşıyan kayıt). Firma yetkisiyle sınırlı (izinli_firmalar).
         */
        get: operations["anahtar_cakisma_api_settings_anahtar_cakisma_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/backups": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Backups
         * @description Yedekler, en yeni önce: ad, zaman, sebep, boyut (bayt), geri al'ı bu yedeğe bağlı yüklemeler (Tur 18A).
         */
        get: operations["list_backups_api_settings_backups_get"];
        put?: never;
        /**
         * Create Backup
         * @description Elle yedek.
         */
        post: operations["create_backup_api_settings_backups_post"];
        /**
         * Delete Backups
         * @description Çoklu yedek silme: `{"adlar": [...]}`. Bir ad bile geçersiz / yok / en yeni ise HİÇBİRİ silinmez.
         *     Yanıt: silinen, adet, bosalan_bayt, silinemeyen, geri_alinamaz (bağlı yüklemeler), uyari.
         */
        delete: operations["delete_backups_api_settings_backups_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/backups/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Delete Backup
         * @description Tek yedek silme (kurallar çoklu ile aynı).
         */
        delete: operations["delete_backup_api_settings_backups__name__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/settings/backups/{name}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Restore Backup
         * @description Seçilen yedeğe geri dön. Önce mevcut durumun yedeği alınır (`geri-donus-oncesi`).
         *     Yalnız veri tabloları döner; kullanıcılar, oturumlar ve denetim kaydı korunur.
         */
        post: operations["restore_backup_api_settings_backups__name__restore_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/quotes/comparisons": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Comparisons */
        get: operations["list_comparisons_api_quotes_comparisons_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/quotes/savings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Savings
         * @description Tasarruf bulucu (Tur 4 M1b): "en ucuz teklifle alınsaydı" — ürün satırları para birimi başına ayrı,
         *     sayfalı; `totals_by_currency` sayfadan bağımsız TAM toplamdır. `product_id` verilirse kalem ayrıntısı
         *     (`items`) da döner. Tanım ve dışlanan kalem sayıları `basis`'te (app.services.analytics.tasarruf).
         *     Mesaj 30: `tf` yalnız LİSTEYİ (data/total/tablo_ozet) daraltır; `totals_by_currency`/`toplam_try` sayfa özeti
         *     olarak Süzgeç kapsamında kalır (Siparişler KPI'ları gibi).
         */
        get: operations["savings_api_quotes_savings_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/quotes/donem-ozeti": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Donem Ozeti
         * @description Tur 41 A — Dönem satınalma özeti (app.services.analytics.donem_ozeti): ilk N ürün (adet, ort. birim fiyat, diğer
         *     teklif ortalaması, ortalamaya göre tasarruf, vade), toplam tasarruf, malzeme/hizmet (ürün grubundan). Evrak tipi alan süzgeciyle
         *     (`?f=evrak_tipi:PO001`). Kişi kırılımı (`kisiler`) yalnız `ekip.kisi` izniyle; yoksa `kisiler` null + `kisi_izni` false.
         */
        get: operations["donem_ozeti_api_quotes_donem_ozeti_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/quotes/comparisons/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Comparison */
        get: operations["get_comparison_api_quotes_comparisons__key__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/quotes/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Quotes Summary
         * @description `tasarruf=true` (Tur 10 T10B2, KPI "Gerçekleşen tasarruf"): Özet ek ucunun `tasarruf` bloğu — AYNI fonksiyon
         *     (analiz_ekranlari.gerceklesen_tasarruf), aynı yıl/firma; TL ve döviz ayrı, kur çevrilmez.
         */
        get: operations["quotes_summary_api_quotes_summary_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/orders.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Orders
         * @description Sipariş listesi (sipariş başına tek satır) — /api/orders/ ile aynı filtre ve sıralama. `?secim=siparis:…` ya da
         *     `tedarikci:…` verilirse yalnız seçilen kayıtlar (süzgeçten bağımsız; yetkisiz/bulunmayan düşer, sayısı notta).
         */
        get: operations["export_orders_api_export_orders_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/suppliers.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Suppliers
         * @description Tedarikçi listesi — /api/suppliers/ ile aynı filtre, sekme, sıralama ve süzgeç (firma/yıl + alan süzgeci
         *     `?f=`; Tur 5 E2a son tur N2): satır kümesi ve tutarlar ekrandaki listeyle aynı yardımcılardan. `?secim=tedarikci:…`
         *     verilirse yalnız seçilen tedarikçiler (süzgeçten bağımsız; yetkisiz/bulunmayan düşer, sayısı notta).
         */
        get: operations["export_suppliers_api_export_suppliers_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/quotes.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Quotes
         * @description Teklif karşılaştırma tablosu — /api/quotes/comparisons ile aynı filtre (durum, para birimi) ve sıralama.
         *     `keys` (grup anahtarı, tekrarlı, ≤1000) verilirse yalnız SEÇİLİ gruplar — süzgeçten bağımsız (Tur 18E2); yetkisiz
         *     ya da bulunmayan anahtar düşer, yalnız SAYISI notta ve `X-Secim-Atlanan` başlığında.
         */
        get: operations["export_quotes_api_export_quotes_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/order-items.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Order Items
         * @description Kalem listesi → Excel: /api/orders/items ile AYNI sorgu, süzgeç, sıralama ve sapma (orders.kalem_sorgusu).
         *     `item_ids` (tekrarlı, ≤1000) verilirse yalnız SEÇİLİ kalemler — süzgeçten bağımsız (Tur 18E2: yıl/firma/tedarikçi/
         *     ürün/para birimi/arama/sapma/alan süzgeci uygulanmaz); görünmeyen (yetkisiz ya da olmayan) kimlik düşer, yalnız
         *     SAYISI Dayanak sayfasına ve `X-Secim-Atlanan` başlığına yazılır (varlığı sızmaz). GET: izleyici dışa
         *     aktarabilir (yazma ucu değildir). Denetim kaydı diğer dışa aktarmalarla aynı.
         */
        get: operations["export_order_items_api_export_order_items_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/talepler.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Talepler
         * @description Talepler listesi → Excel: /api/talepler/ ile AYNI satır kümesi, tablo filtresi ve sıralama.
         */
        get: operations["export_talepler_api_export_talepler_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/products.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Products
         * @description Ürün listesi → Excel: /api/products/ ile AYNI hesap (products.urun_listesi + suz_ve_sirala). `product_ids`
         *     (tekrarlı, ≤1000) verilirse yalnız SEÇİLİ ürünler — süzgeçten bağımsız (Tur 18E2: yıl/firma/sekme/arama/tedarikçi/
         *     para birimi/alan süzgeci uygulanmaz); görünmeyen kimlik düşer, yalnız SAYISI Dayanak sayfasına ve
         *     `X-Secim-Atlanan` başlığına yazılır (varlığı sızmaz).
         */
        get: operations["export_products_api_export_products_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/savings.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Savings
         * @description Teklifler › Tasarruf fırsatı listesi → Excel: ekrandaki tasarruf bulucu ile AYNI hesap, süzgeç (yıl/firma/para
         *     birimi), tablo filtresi (`tf`) ve sıra (varsayılan: para birimi, sonra tasarruf azalan; `siralama` verilirse o).
         *     Tutarlar ürünün para biriminde; para birimleri toplanmaz.
         */
        get: operations["export_savings_api_export_savings_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/products/{product_id}/teklifler.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Urun Teklifleri
         * @description Ürün teklif geçmişi → Excel (Tur 43 T1): /api/products/{id}/teklifler ile AYNI hesap (tasarruf.urun_teklif_gecmisi).
         *     Fiyat teklifin kendi para birimi ve ölçü biriminde; kur çevrilmez. Görünmeyen ürün → 404.
         */
        get: operations["export_urun_teklifleri_api_export_products__product_id__teklifler_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/risk.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Risk
         * @description Risk › açık sekmenin tablosu → Excel (Tur 19A1): ekrandaki sütunlar ve sıra; satırlar ekranın uçlarıyla aynı
         *     fonksiyondan (`/api/analytics/risk`, `/uyum`, `/api/analiz/gecikmis-kalem`, `/risk-turleri`), tablonun tamamı.
         */
        get: operations["export_risk_api_export_risk_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/teklif-karsilastirma/{order_id}.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Teklif Karsilastirma
         * @description Sipariş çekmecesi › Teklifler › karşılaştırma pop-up'ı → Excel (Tur 30-B, Mesaj 20). Kaynak ucu
         *     /api/orders/{id}/teklif-karsilastirma (AYNI fonksiyon, aynı sıra, aynı TL karşılığı; Excel yeniden hesaplamaz).
         *     Yetkisiz/olmayan sipariş 404 (uçla aynı).
         */
        get: operations["export_teklif_karsilastirma_api_export_teklif_karsilastirma__order_id__xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/uyum.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Uyum
         * @description Süreç ve uyum → Excel (Tur 19A1): ana sayfa "Onay kaydı boş" tablosu; ekrandaki diğer kart tabloları (yer tutucu,
         *     bantlar, bölünmüş, onay hızı, talep eden) ayrı sayfalar. Kaynak `/api/analytics/uyum` (aynı fonksiyon).
         */
        get: operations["export_uyum_api_export_uyum_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/performans.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Performans
         * @description Performans → Excel (Tur 19A1): ana sayfa Tedarikçi karnesi (ekrandaki kapsam ve sıra: Tam teslim artan);
         *     ek sayfalar Firmaya göre tam teslim ve Teslim süresi dağılımı. Kaynak ekranın uçları (aynı fonksiyonlar).
         */
        get: operations["export_performans_api_export_performans_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/mali-isler.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Mali Isler
         * @description Mali İşler (Nakit ve vade) → Excel (Tur 19A1): ekrandaki her kart tablosu ayrı sayfa (peşin/kart, vade, döviz,
         *     yaşlandırma, faturalı-teslimsiz). Kaynak `/api/analiz/nakit` (aynı fonksiyon); tutarlar KDV hariç, kur çevrimli TRY.
         */
        get: operations["export_mali_isler_api_export_mali_isler_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/harcama.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Harcama
         * @description Harcama (Analiz) → Excel (Tur 19A2): ana sayfa "Ürünler (harcamaya göre)" tablosu; ek sayfalar ABC sınıfları,
         *     Kraljic matrisi noktaları, Paranın yolu bağları. Kaynak ekranın uçları (`/api/analytics/pareto`, `/kraljic`,
         *     `/sankey`, tek kaynak = `/risk` limit 500) — aynı fonksiyonlar. Kilitli (AnalysisLock) kart → boş sayfa + not.
         */
        get: operations["export_harcama_api_export_harcama_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/fiyat.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Fiyat
         * @description Fiyat → Excel (Tur 19A2): ana sayfa Kardeş firma fiyat farkı; ek sayfalar Konsolidasyon fırsatı, Fiyat endeksi,
         *     İlk alıma göre değişim (ısı haritası) ve ekranda AÇIK anomali listesi. Kaynak `/api/analiz/fiyat` (aynı fonksiyon).
         */
        get: operations["export_fiyat_api_export_fiyat_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/portfoy.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Portfoy
         * @description Tedarikçi portföyü → Excel (Tur 19A2): ekrandaki her kart ayrı sayfa (segmentler, HHI, kazanım, fiyat artış hızı,
         *     kuyruk, ortak tedarikçi). Kaynak `/api/analiz/portfoy` (aynı fonksiyon); tutarlar kur çevrimli TRY.
         */
        get: operations["export_portfoy_api_export_portfoy_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/kesfet.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Kesfet
         * @description Keşfet → Excel (Tur 19A2): ekrandaki kırılım tablosu (boyut × ölçü, varsa ikinci boyut sütunları), ilk 50 değer +
         *     "Diğer" + "(boş)" satırları. Kaynak `/api/analytics/breakdown` (aynı fonksiyon, aynı limit).
         */
        get: operations["export_kesfet_api_export_kesfet_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/ozet.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Ozet
         * @description Özet panosu → Excel (Tur 52b): ekrandaki her kart ayrı sayfa. İlk sayfa Göstergeler (ana), ek sayfalar Paranın
         *     yolu, Risk defteri, Aylık harcama. Boş değer "veri yok" (0 değil); yetki ve süzgeç ekran uçlarıyla aynı.
         */
        get: operations["export_ozet_api_export_ozet_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/nakliye.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Nakliye
         * @description Analizler › Nakliye panosu → Excel (Tur 60-A): ekrandaki her kart ayrı sayfa. Veri ekranın ucu
         *     `/api/analytics/nakliye` ile AYNI fonksiyon (kapsam: firma yetkisi + yıl/firma + alan süzgeci); boş "veri yok".
         */
        get: operations["export_nakliye_api_export_nakliye_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/veri-kapsami.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Veri Kapsami
         * @description Analizler › Veri kapsamı → Excel (Tur 60-A): Özet · Sıradaki adımlar · Alanlar ve kapsamı · Analizler (her
         *     durum bölümü). Veri ekranın ucu `/api/capabilities` ile AYNI fonksiyon; boş yüzde "veri yok" (0 değil).
         */
        get: operations["export_veri_kapsami_api_export_veri_kapsami_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/yonetici.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Yonetici
         * @description Yönetici Göstergeleri panosu → Excel (Tur 60-A): Göstergeler · Sipariş birleştirme · Kural dışı · Seri onay.
         *     Kapı: ekran `yonetici` (GİZLİ) VE export.excel — izin yoksa 403 ekran_kapali (ESLEME). Veri kartların uçlarıyla
         *     AYNI fonksiyon (`yonetici._kart`: kişi izni + satınalmacı adı gizleme dahil); ad gizli rolde Alıcı sütunu yok.
         */
        get: operations["export_yonetici_api_export_yonetici_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/yonetici/pazarlik/{supplier_id}.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Yonetici Pazarlik
         * @description Yönetici › Pazarlık hazırlık kartı → Excel (Tur 60-A2): her kart ayrı sayfa. Kapı: ekran `yonetici` (GİZLİ) VE
         *     export.excel (ESLEME). Veri ekranın ucu `/api/yonetici/pazarlik/{id}` ile AYNI fonksiyon (`pazarlik_karti`:
         *     görünmeyen tedarikçi = olmayanla aynı 404); kartta satınalmacı adı yok. Boş "veri yok" (0 değil).
         */
        get: operations["export_yonetici_pazarlik_api_export_yonetici_pazarlik__supplier_id__xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/export/yonetici/kategori/{category_id}.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Yonetici Kategori
         * @description Yönetici › Kategori yöneticisi paneli → Excel (Tur 60-A2): her kart ayrı sayfa. Kapı: ekran `yonetici` (GİZLİ)
         *     VE export.excel (ESLEME). Veri ekranın ucu `/api/yonetici/kategori/{id}` ile AYNI fonksiyon (`kategori_paneli`);
         *     panelde satınalmacı adı yok. Boş "veri yok" (0 değil).
         */
        get: operations["export_yonetici_kategori_api_export_yonetici_kategori__category_id__xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/categories/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Category Tree
         * @description Kategori ağacı + doğrudan/toplam ürün sayısı ve harcama + kategorisiz kalan.
         */
        get: operations["category_tree_api_categories__get"];
        put?: never;
        /**
         * Create Category
         * @description Elle kategori oluştur (Tur 18E4): {"name": "...", "parent_id": 3 | null}. Ad kullanıcıdan gelir.
         */
        post: operations["create_category_api_categories__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/categories/kategorisiz": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Kategorisiz
         * @description Tur 53 P0b (Mesaj 38): kategorisiz ürünler, SUNUCU sayfalı; `toplam` süzgeçsiz küme büyüklüğü.
         */
        get: operations["kategorisiz_api_categories_kategorisiz_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/categories/suggest": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Suggest
         * @description Kuru çalıştırma: hangi kural hangi kategoriye kaç ürün/harcama götürür. DB'ye yazmaz.
         */
        post: operations["suggest_api_categories_suggest_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/categories/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Apply
         * @description Kuralları uygular; elle atanmış ve dışarıdan atanmış ürünlere dokunmaz.
         */
        post: operations["apply_api_categories_apply_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/categories/products/{product_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Assign Product
         * @description Elle atama: {"category_id": 12} ya da {"category_id": null} (kategorisiz kilidi).
         *     {"otomatik": true} elle kilidi kaldırır.
         */
        put: operations["assign_product_api_categories_products__product_id__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/categories/products": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Assign Products Bulk
         * @description Seçimden toplu elle atama (Tur 18E4): {"product_ids": [..], "category_id": 12 | null}.
         */
        put: operations["assign_products_bulk_api_categories_products_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/categories/{category_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Rename Category */
        put: operations["rename_category_api_categories__category_id__put"];
        post?: never;
        /**
         * Delete Category
         * @description Kategori sil (Tur 18E4). Ürünleri kategorisiz'e düşer, alt kategoriler üste bağlanır; sayılar yanıtta ve
         *     denetim kaydında. Geri alınamaz (yalnız yedekten).
         */
        delete: operations["delete_category_api_categories__category_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Capabilities */
        get: operations["get_capabilities_api_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/capabilities/katalog": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Katalog
         * @description Analiz kataloğu (Geniş analizler + Veri yol haritası): sütun → analiz → ekran, gerçek kapsamla.
         */
        get: operations["get_katalog_api_capabilities_katalog_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/products/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Products
         * @description Ürün listesi (Tur 5 İş B). Sekme süzgeçleri SUNUCUDA (`sekme`); sekme sayıları tek istekte (`counts`).
         *     Tanımlar, eşikler, karşılaştırılamayan ürün sayısı ve nedeni `basis`'te. Tur 39 U2: `bas`/`bit` tarih aralığı
         *     (yıl yerine; kural basis.period.donem_kurali).
         */
        get: operations["list_products_api_products__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/products/{product_id}/fiyat-gecmisi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Urun Fiyat Gecmisi
         * @description Ürün çekmecesi Fiyat geçmişi (Tur 7 M1 + M2): TÜM dönem, seri = firma × para birimi × ölçü birimi; 10× şüpheli
         *     ölçek dışı; değişim icgoru.onceki_alim (tek kaynak). Kurallar ve dayanak yanıtın `basis`'inde. Hesap:
         *     app/services/analytics/fiyat_gecmisi.py. Görünmeyen ürün → 404 (var olmayanla aynı yanıt).
         *     Tur 43 T1: `bas`/`bit` verilirse yalnız aralıktaki alımlar (Ürünler tarih aralığı / çekmece kapsamı); aralıksız birebir eski.
         */
        get: operations["urun_fiyat_gecmisi_api_products__product_id__fiyat_gecmisi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/products/{product_id}/teklifler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Urun Teklifleri
         * @description Ürünün HAM teklif geçmişi (Tur 43 T1): tarih × tedarikçi × fiyat × birim × para birimi × miktar × talep no × vade
         *     (gün) × durum (kazandı / kaybetti / kazanan belirsiz / önceki teklif referansı / bağlanamadı) — alıma bağlanmamış
         *     teklifler dahil. Durum TEK teklif yolundan (tasarruf.TeklifBaglayici). Firma yetkisi + `company_id`; sütun kuralı
         *     teklifleri gizliyorsa `kapsam_disi`. Görünmeyen ürün → 404. Excel: /api/export/products/{id}/teklifler.xlsx.
         */
        get: operations["urun_teklifleri_api_products__product_id__teklifler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/icgoru/kalem/{item_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Icgoru Kalem */
        get: operations["icgoru_kalem_api_icgoru_kalem__item_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/icgoru/siparis/{order_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Icgoru Siparis */
        get: operations["icgoru_siparis_api_icgoru_siparis__order_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/icgoru/urun/{product_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Icgoru Urun */
        get: operations["icgoru_urun_api_icgoru_urun__product_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/icgoru/tedarikci/{supplier_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Icgoru Tedarikci */
        get: operations["icgoru_tedarikci_api_icgoru_tedarikci__supplier_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/icgoru/firma/{company_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Icgoru Firma */
        get: operations["icgoru_firma_api_icgoru_firma__company_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/icgoru/kalem/{item_id}/fiyat-dagilimi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Icgoru Kalem Fiyat Dagilimi
         * @description Kalem çekmecesi Fiyat sekmesi (Tur 7 M7): kalemin ürün fiyat dağılımındaki yeri (aynı para birimi, tüm görünür
         *     firmalar). Hesap: app/services/analytics/fiyat_gecmisi.kalem_fiyat_dagilimi.
         */
        get: operations["icgoru_kalem_fiyat_dagilimi_api_icgoru_kalem__item_id__fiyat_dagilimi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/icgoru/firma/{company_id}/profil": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Icgoru Firma Profili
         * @description Firma çekmecesi Özet (M8): kategori dağılımı, tedarikçi yoğunlaşması (HHI), dönem eğilimi.
         */
        get: operations["icgoru_firma_profili_api_icgoru_firma__company_id__profil_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/filters/fields": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Fields
         * @description Süzgeçlenebilir alanlar: tanınan (standart) + serbest (içeri aktarılan `extra`). Doluluk ve farklı
         *     değer sayısı firma/yıl + DİĞER aktif alan süzgeçleri (`?f=`) kapsamında ölçülür — değer listesiyle (/values) AYNI
         *     kural: alanın kendi süzgeci kendi sayımını daraltmaz. Tur 90-A (karar: "kendini seçince alakasız süzgeçler de
         *     geliyor"): eskiden alan süzgeçleri hiç uygulanmıyordu; "Benim verilerim" açıkken menü bütün satınalmacıların
         *     alanlarını ve değer sayılarını gösteriyordu. `?f=` verilmezse sonuç birebir eskisi (alan geçerlilik listesi).
         *     Seçim (`?secim=`) varken alan süzgeci veri uçlarında uygulanmaz → burada da uygulanmaz.
         *     Değeri olmayan alan listelenmez (`hidden_empty`: alan + ad — geçerli ama bu kapsamda boş).
         */
        get: operations["list_fields_api_filters_fields_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/filters/values": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Values
         * @description Bir alanın değerleri + SİPARİŞ sayısı: mevcut firma/yıl + DİĞER aktif süzgeçlerle (alanın kendi
         *     süzgeci sayımı daraltmaz). "(boş)" ayrı kova (`empty`), hiçbir değere katılmaz. `label`: kod sözlüğündeki ad
         *     (Tur 5 F; yoksa ham değer), kimlik alanlarında kayıt adı; `value` her zaman koddur. Tur 77: `boyut_kapisi` taşıyan alan
         *     kapı kapalıyken (`tesis.boyut_acik`) değer ve "(boş)" kovası vermez, yanıt biçimi ve dayanak aynı kalır.
         */
        get: operations["list_values_api_filters_values_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/filters/count": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Filtered Count
         * @description Aktif süzgeçlerle sipariş sayısı + süzgeçsiz (firma/yıl) sayı + HER süzgeç kaldırılınca kaç sipariş
         *     geleceği (0 kayıt ekranı: "Firma süzgecini kaldır · 2 sipariş"). Sayılar isteğin yetkisiyle. `?adim=1`:
         *     `adimlar[i].orders` = ilk i+1 süzgeç (f sırası) uygulanınca kalan sipariş — son adım `orders` ile aynı.
         */
        get: operations["filtered_count_api_filters_count_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/views": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Views
         * @description Kendi görünümlerim + paylaşılanlar (ekran verilirse yalnız o ekranınkiler). Sıra: benimkiler önce, ada göre.
         *     Tur 46-A: `?sistem=1` ve kişi izni varsa EN BAŞTA sistem görünümü "Benim verilerim" (id 0, `system`); tablo
         *     görünümü ekranlarında (`tablo-*`) yok — o bir sayfa süzgecidir. Kişi izni yoksa hiç listelenmez (yetki = yokluk).
         *     Bayraksız istek eski listeyi döner (sistem görünümünü tanımayan istemci düzenle/sil düğmesi çizmesin).
         */
        get: operations["list_views_api_views_get"];
        put?: never;
        /** Create View */
        post: operations["create_view_api_views_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/views/{view_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Update View
         * @description Yeniden adlandır / üzerine kaydet / paylaşımı aç-kapa — yalnız sahibi.
         */
        put: operations["update_view_api_views__view_id__put"];
        post?: never;
        /**
         * Delete View
         * @description Yalnız sahibi siler (yönetici dahil başkası 403).
         */
        delete: operations["delete_view_api_views__view_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analiz/fiyat": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Analiz Fiyat
         * @description Fiyat ekranı: zincir fiyat endeksi, ısı haritası, önceki alıma göre pahalı, konsolidasyon fırsatı, kardeş firma
         *     farkı, anomali ve birim şüphesi. Tek karşılaştırma kuralı (X6) basis'te.
         *     Tur 40 R2: `bas`/`bit` (Ürünler tarih aralığı) — aralık yıl YERİNE geçer; yoksa yanıt birebir eski. Geçersiz → 400.
         */
        get: operations["analiz_fiyat_api_analiz_fiyat_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analiz/portfoy": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Analiz Portfoy
         * @description Tedarikçi portföyü: segmentler (Tedarikçiler sekmesiyle tek tanım), HHI (kategori kök grubu), kazanım oranı, fiyat artış hızı, kuyruk harcama,
         *     firmalar arası ortak tedarikçi.
         */
        get: operations["analiz_portfoy_api_analiz_portfoy_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analiz/nakit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Analiz Nakit
         * @description Nakit ve vade: peşin/kart payı, aynı tedarikçide firmalara göre vade + işletme sermayesi etkisi, döviz payı,
         *     faturası gelmemiş yaşlandırma, faturalı-teslimsiz; ödeme tarihi / cari döküm kilitli.
         */
        get: operations["analiz_nakit_api_analiz_nakit_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analiz/risk-turleri": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Analiz Risk Turleri
         * @description Risk yapısal türleri (M9): yoğunlaşma (firma × kategori HHI), dövizli açık taahhüt (para birimi ayrı), kilit kişi
         *     (kişi adı yalnız yönetici), oynak tek kaynak + kilitli türler. Türler toplanmaz; üst çubuk Risk sayacına girmez.
         */
        get: operations["analiz_risk_turleri_api_analiz_risk_turleri_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analiz/ozet-ek": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Analiz Ozet Ek
         * @description Özet ek (M10): tam teslim (zamanında kilitli), açık taahhüt + yaş, dövizli taahhüt, kontrol altındaki harcama,
         *     gerçekleşen tasarruf, fiyat enflasyonu, döviz maruziyeti, kur sapması sayısı; bütçe/yıldan yıla kilitli.
         */
        get: operations["analiz_ozet_ek_api_analiz_ozet_ek_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analiz/gecikmis-kalem": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Analiz Gecikmis Kalem
         * @description Risk › Gecikmiş açık kalem (Mesaj 14 N1): termini veri tarihinden önce kalmış, teslimi tamamlanmamış (kısmi dahil),
         *     iptal dışı kalemler; tutar yalnız açık kısım (TL, kur çevrimli). Termin hiç yoksa durum 'kilitli' (sayı null, 0 DEĞİL).
         *     Sekme süzgeci: tedarikçi (`supplier_id`), firma (`firma_id`), tesis (`tesis_id`) — yetki dışı firma po_filter'dan geçmez;
         *     görünmeyen ya da var olmayan tesis 403 (`?f=tesis:` kuralı, varlık sızmaz).
         */
        get: operations["analiz_gecikmis_kalem_api_analiz_gecikmis_kalem_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/analiz/firma-gostergeleri": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Analiz Firma Gostergeleri
         * @description Performans + Nakit ve vade firma satırları (Mesaj 14 N3): firma başına Zamanında (OTIF), ortalama gecikme, kapanma
         *     süresi · faturası gelmemiş TL, fatura–sipariş farkı TL, mükerrer fatura. Her değer dayanak (n) + veri yoksa neden.
         */
        get: operations["analiz_firma_gostergeleri_api_analiz_firma_gostergeleri_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/katalog": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Katalog */
        get: operations["katalog_api_raporlar_katalog_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/calistir": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Calistir */
        get: operations["calistir_api_raporlar_calistir_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/excel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Excel */
        get: operations["excel_api_raporlar_excel_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Raporlar */
        get: operations["list_raporlar_api_raporlar_get"];
        put?: never;
        /** Create Rapor */
        post: operations["create_rapor_api_raporlar_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/{rapor_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Update Rapor */
        put: operations["update_rapor_api_raporlar__rapor_id__put"];
        post?: never;
        /** Delete Rapor */
        delete: operations["delete_rapor_api_raporlar__rapor_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/hazir/{hazir_id}.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Hazir Excel */
        get: operations["hazir_excel_api_raporlar_hazir__hazir_id__xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/hazir/{hazir_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Hazir Rapor */
        get: operations["hazir_rapor_api_raporlar_hazir__hazir_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/alicilar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Alicilar
         * @description Paylaşım/zamanlama alıcı seçimi: yalnız Denk kullanıcıları (etkin) ve profilleri — adres/e-posta yok. EK4 revize
         *     (KAPI 2026-10-04): yalnız paylaşabilen/zamanlayabilen oturuma; ad = görünen ad (yoksa kullanıcı adı) — dahili meslektaş
         *     listesi. "Tüm kullanıcılar" yalnız Yönetici'ye (başkası seçemez).
         */
        get: operations["alicilar_api_raporlar_alicilar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/{rapor_id}/paylasim": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Paylasim */
        get: operations["paylasim_api_raporlar__rapor_id__paylasim_get"];
        /**
         * Paylasim Degistir
         * @description Paylaşımın TAMAMI yenisiyle değişir (kişi + profil; "Tüm kullanıcılar" = profil 0). YALNIZ SAHİBİ. Denetim kaydı
         *     fail-closed (yazılamazsa paylaşım değişmez).
         */
        put: operations["paylasim_degistir_api_raporlar__rapor_id__paylasim_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/alici-gorunumu": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Alici Gorunumu
         * @description Alıcı satırı ("sizinle aynı" / "yalnız 120: …") ve "Onun gözüyle" (tam=1: raporun tamamı). Hesap HEDEF ∩ BAKAN
         *     yetkisiyle: hedef daha genişse fazlası gösterilmez (bakanın göremediği sayı üretilmez). "Tüm kullanıcılar" hedefinin
         *     tek bir yetkisi yoktur → sayı yok, "herkes kendi yetkisiyle".
         */
        get: operations["alici_gorunumu_api_raporlar_alici_gorunumu_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/zamanlamalar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Zamanlamalar
         * @description Kütüphane › Zamanlananlar: kendi kurduklarım; Yönetici hepsini görür ve değiştirir (tasarım F).
         */
        get: operations["zamanlamalar_api_raporlar_zamanlamalar_get"];
        put?: never;
        /** Zamanlama Ekle */
        post: operations["zamanlama_ekle_api_raporlar_zamanlamalar_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/zamanlamalar/onizle": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Zamanlama Onizle
         * @description Tur 78: Zamanla penceresi "Sonraki gönderim … : aralık" satırı. Hesap gönderimle AYNI (P.kayan_aralik) ve sunucuda:
         *     tarayıcının saati ya da ikinci bir tarih hesabı yok. Veri okumaz.
         */
        get: operations["zamanlama_onizle_api_raporlar_zamanlamalar_onizle_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/zamanlamalar/{zamanlama_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Zamanlama Degistir */
        put: operations["zamanlama_degistir_api_raporlar_zamanlamalar__zamanlama_id__put"];
        post?: never;
        /** Zamanlama Sil */
        delete: operations["zamanlama_sil_api_raporlar_zamanlamalar__zamanlama_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/gonderilenler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Gonderilenler
         * @description Tur 83-E (karar: "kullanıcının gönderdiği raporları da görmek isterim, kullanıcı bazlı"): bir kullanıcının
         *     paylaştığı ve zamanladığı raporların gönderim listesi. Kendi listesi herkese; BAŞKASININ listesi yalnız Yönetici'ye
         *     (önizlemesiz — _yonetici_rolu), diğerine 403. Yönetici başkasının listesini açınca denetim kaydı. Yönetici yanıtında
         *     seçim kutusu için kullanıcı listesi (kimlik + görünen ad) ve her gönderimin görüntü kaydı (gelen_id).
         */
        get: operations["gonderilenler_api_raporlar_gonderilenler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/gonderilenler/kayit/{gelen_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Gonderilen Goruntu
         * @description Tur 83-E: gönderimin görüntüsü (alıcının kutusuna düşen sabit ekran) — YALNIZ Yönetici. Gelen kaydının kendi
         *     kapısı (_gelen: yalnız sahibine) burada Yönetici için gönderim kaydına açılır; bilgi kaydı ve kendine düşen kayıt
         *     gönderim değildir (404). Okuyan Yönetici'nin GÜNCEL yetkisiyle alıcı görünümü kuralları aynen (_GelenKapisi:
         *     yetki daraldıysa içerik yok, ad gizliyse ad sütunu ayıklanır). Excel dosyası alıcınındır, açılmaz. Başkasının
         *     gönderimi açılınca denetim kaydı.
         */
        get: operations["gonderilen_goruntu_api_raporlar_gonderilenler_kayit__gelen_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/gelen": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Gelen Kutusu */
        get: operations["gelen_kutusu_api_raporlar_gelen_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/gelen/sayi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Gelen Sayi */
        get: operations["gelen_sayi_api_raporlar_gelen_sayi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/gelen/{gelen_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Gelen Kaydi */
        get: operations["gelen_kaydi_api_raporlar_gelen__gelen_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/gelen/{gelen_id}/okundu": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Gelen Okundu */
        post: operations["gelen_okundu_api_raporlar_gelen__gelen_id__okundu_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/gelen/{gelen_id}/dosya": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Gelen Dosya */
        get: operations["gelen_dosya_api_raporlar_gelen__gelen_id__dosya_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/{rapor_id}/haric/onizleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Haric Onizleme
         * @description Etki önizlemesi (KAYDETMEZ): önce → sonra (tutar, kalem, sipariş, ağırlık, miktar, raporun ölçüleri) + satır etkileri.
         */
        post: operations["haric_onizleme_api_raporlar__rapor_id__haric_onizleme_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/{rapor_id}/haric": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Haric Ekle
         * @description Rapordan çıkar. kapsam=rapor → tanıma yazılır (paylaşım/zamanlama/gelen kutusunda tanımla gider); kapsam=kural →
         *     kalıcı kural (yalnız yönetici; tüm analiz ve raporlarda). Dönen: {rapor_id, eklenen | kural_id}; sonuç için calistir.
         */
        post: operations["haric_ekle_api_raporlar__rapor_id__haric_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/{rapor_id}/haric/{haric_id}/geri-al": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Haric Geri Al
         * @description Yalnız bu rapor çıkarmasını geri al (kalıcı kural Ayarlar'dan geri alınır). Toplamlar bir sonraki çalıştırmada döner.
         */
        post: operations["haric_geri_al_api_raporlar__rapor_id__haric__haric_id__geri_al_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/{rapor_id}/haric/not": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Haric Not
         * @description Notu gizle / göster (S3=A): gizlemek çıkarmayı GERİ ALMAZ; rozet ve kayıt sayısı herkese kalır.
         */
        put: operations["haric_not_api_raporlar__rapor_id__haric_not_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/hazir/{hazir_id}/haric/onizleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Hazir Haric Onizleme */
        post: operations["hazir_haric_onizleme_api_raporlar_hazir__hazir_id__haric_onizleme_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/raporlar/hazir/{hazir_id}/haric": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Hazir Haric Ekle
         * @description Hazır rapora ilk çıkarma: hazır rapor HERKES için değişmez — tanımın kopyası (motor tanımı + kapsam + çıkarma)
         *     kullanıcının Raporlarım'ına `ad` ile kaydedilir. kapsam=kural: kopya yok, kalıcı kural (yalnız yönetici).
         */
        post: operations["hazir_haric_ekle_api_raporlar_hazir__hazir_id__haric_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/bulgular/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Bulgular
         * @description Kural başına bir bulgu (11 kural): hesap durumu (bulgu | temiz = gerçek sıfır | veri_yok | kilitli |
         *     kapsam_disi), sayı, TRY tutarı (kur çevrimli, kur yok hariç + sayaç), kanıt satırları (ilk 20) ve durum
         *     (açık | işaretli | kapatıldı | yeniden açıldı, atanan) — durum YALNIZ kısıtsız görünümde; kısıtlı görünümde
         *     (firma kısıtı ya da sütun kuralı) durum alanları ve durum sayaçları yoktur, `basis.kisitli` + `durum_notu`.
         *     Sıra X3 (basis.sira).
         */
        get: operations["bulgular_api_bulgular__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/bulgular/kanit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Bulgu Kaniti
         * @description Tur 36-D: tek kuralın kanıt kayıtları, sayfalı (`/` yalnız ilk 20'yi verir; Bulgu çekmecesi "Kayıtlar"
         *     sekmesi kalanını buradan 20'şer okur). Kapsam ve yetki `/` ile AYNI (aynı önbellek anahtarı: dönem + firma +
         *     alan süzgeci + firma/sütun yetkisi). Durum bilgisi içermez — kısıtlı görünümde de aynı yanıt.
         */
        get: operations["bulgu_kaniti_api_bulgular_kanit_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/bulgular/gecmis": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Bulgu Gecmisi
         * @description Bu kapsamdaki bulguların durum geçmişi (yeniden eskiye). `kural` verilirse yalnız o kural. Kullanıcı silinse de
         *     kayıt ve adı kalır. Kapanış imzası (iç karma) döndürülmez. Kısıtlı görünümde (firma kısıtı ya da sütun kuralı)
         *     geçmiş DÖNMEZ: satır listesi boş, `kisitli` + not (denetim D3a B2).
         */
        get: operations["bulgu_gecmisi_api_bulgular_gecmis_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/bulgular/excel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Bulgular Exceli
         * @description Bulgular ekranının Excel'i: kural başına bir satır (ekrandaki sayı, TRY tutarı, kur yok, hariç tutulanlar,
         *     neden ve tanım), kanıt listeleri ("Kanıt" sayfası, ekrandaki ilk satırlar + tam sayı) ve yalnız kısıtsız
         *     görünümde durum sütunları + "Geçmiş" sayfası. Dayanak: süzgeç, veri yetkisi ve kapsam dışı notu.
         */
        get: operations["bulgular_exceli_api_bulgular_excel_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/bulgular/eylem": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Bulgu Eylemi
         * @description Yalnız yönetici: işaretle / işareti kaldır / ata / kapat (neden zorunlu) / yeniden aç. Kapsam sorgu
         *     parametrelerinden (GET ile aynı). Bulgu şu an tetiklenmiyorsa (temiz / veri yok) işaretle-ata-kapat 409.
         */
        post: operations["bulgu_eylemi_api_bulgular_eylem_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/karsilastir/urun": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Karsilastir Urun
         * @description 2–6 ürün yan yana: harcama/sipariş (işaretsiz), tedarikçi sayısı, son fiyat (aynı pb+birim), 12 ay değişim,
         *     en ucuz tedarikçi, tasarruf fırsatı (en büyük fırsat), risk + fiyat geçmişi serileri (pb+birim başına panel).
         */
        get: operations["karsilastir_urun_api_karsilastir_urun_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/karsilastir/tedarikci": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Karsilastir Tedarikci
         * @description 2–6 tedarikçi: harcama/pay/6 ay eğilim (işaretsiz), OTIF, karne, gecikmiş sipariş, açık kalem + ortak ürün
         *     kesişimi ve ürün başına son birim fiyat (aynı pb + birim).
         */
        get: operations["karsilastir_tedarikci_api_karsilastir_tedarikci_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/karsilastir/kalem": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Karsilastir Kalem
         * @description 2–6 sipariş kalemi: talep → onay ve onay → teslim süresi, birim fiyat (aynı pb + birim), ortalamaya göre
         *     (aynı ürün + pb + birim, kalemin onayından önceki 12 ay, kalem hariç), teslim ve fatura durumu (işaretsiz).
         *     Dönem/firma süzgeci UYGULANMAZ (seçilen kalemler); firma ve veri yetkisi uygulanır.
         */
        get: operations["karsilastir_kalem_api_karsilastir_kalem_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/karsilastir/teklif": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Karsilastir Teklif
         * @description 2–6 teklif grubu: teklif sayısı (çok iyi), fiyat aralığı ve fark % (grubun kendi para biriminde; yalnız aynı
         *     para biriminde işaret), seçilen − rakip en ucuz (az iyi), tasarruf (fazla ödenen; en büyük fırsat).
         */
        get: operations["karsilastir_teklif_api_karsilastir_teklif_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/karsilastir/tesis": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Karsilastir Tesis
         * @description Seçili tesislerin sekiz ölçüsü, istenen sırada. 400: kimlik sayısı (2-6) ya da tesis kapısı kapalı. 403: görünmeyen ve
         *     var olmayan kimlik aynı `TESIS_YETKISIZ` (yöneticide de; varlık sızmaz). Veri yoksa `deger: null`, 0 değil.
         */
        get: operations["karsilastir_tesis_api_karsilastir_tesis_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/karsilastir/tesis.xlsx": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Karsilastir Tesis Xlsx
         * @description Ekran tablosunun aynısı: satır = ölçü, her tesise değer + dayanak sütunu. Kapı ve yetki `karsilastir_tesis` ile aynı.
         */
        get: operations["karsilastir_tesis_xlsx_api_karsilastir_tesis_xlsx_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/secim/analiz": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Toplu Analiz
         * @description Seçimin toplu analizi: kapsam · özet KPI · 12 ay eğilim · tedarikçi yoğunlaşması · fiyat değişimi · risk. Seçim
         *     süzgeçten bağımsız (yalnız seçim + yetki); `year`/`company_id`/`?f=` yalnız `genel` kıyasında ve `suzgec_disi` bilgi
         *     sayacında kullanılır.
         */
        get: operations["toplu_analiz_api_secim_analiz_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/listeler/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Listeleri Getir
         * @description Kullanıcının kendi listeleri (yeniden eskiye). `kayit` = okuyanın bugün görebildiği kayıt sayısı.
         */
        get: operations["listeleri_getir_api_listeler__get"];
        put?: never;
        /** Liste Olustur */
        post: operations["liste_olustur_api_listeler__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/listeler/{liste_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Liste Ac
         * @description Listeyi aç: görünen kayıtlar (ad + alt bilgi, kayıt sırasıyla) + silinen sayısı. Toplu analiz / karşılaştırma
         *     için `kayit_ids` doğrudan /api/secim/analiz ve /api/karsilastir/* uçlarına verilir. Teklif listesi (Tur 19B):
         *     `anahtarlar` (grup anahtarları) /api/export/quotes.xlsx?keys= ve /api/karsilastir/teklif uçlarına verilir;
         *     `kayitlar[].anahtar` taşır (ad = talep no, alt = ürün · firma kodu).
         */
        get: operations["liste_ac_api_listeler__liste_id__get"];
        /**
         * Liste Adlandir
         * @description Yeniden adlandır (Tur 18E4). Yalnız sahibi; başkasının listesi 404 (varlığı sızmaz).
         */
        put: operations["liste_adlandir_api_listeler__liste_id__put"];
        post?: never;
        /** Liste Sil */
        delete: operations["liste_sil_api_listeler__liste_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/listeler/{liste_id}/cikar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Liste Kayit Cikar
         * @description Listeden kayıt çıkar (Tur 18E4). Yalnız okuyanın BUGÜN görebildiği kayıt çıkarılır; listede olmayan ya da yetki
         *     dışı kimlik `cikarilamayan` sayılır (ikisi ayrılmaz — yetki dışı kaydın listede olduğu sızmaz). Kaydın kendisine
         *     dokunulmaz. Teklif listesinde `anahtarlar`, diğerlerinde `kayit_ids` (yanlış alan 422 — sahiplikten SONRA).
         */
        post: operations["liste_kayit_cikar_api_listeler__liste_id__cikar_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/ozet": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Ozet
         * @description Sekme sayıları: elle düzeltilecek açık kayıt, benzer ad kümesi (tedarikçi + ürün), kayıt satırı.
         */
        get: operations["ozet_api_veri_duzeltme_ozet_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/elle": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Elle Gruplar */
        get: operations["elle_gruplar_api_veri_duzeltme_elle_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/elle/grup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Elle Grup
         * @description Grubun açık kayıtları: panodaki değer ↔ yeniden eşlenen dosyadaki değer (değerli uç — Mesaj 12 karar 5).
         */
        get: operations["elle_grup_api_veri_duzeltme_elle_grup_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/elle/karar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Elle Karar
         * @description Dosyadakini al (boşalt) · mevcut kalsın · elle düzenle — seçili kayıtlar ya da grubun tümü (açık olanlar).
         */
        post: operations["elle_karar_api_veri_duzeltme_elle_karar_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/geri-al": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Geri Al
         * @description Tek karar (degisiklik_id) ya da aynı adımda yazılan tümü (grup_id). Birleştirme de geri alınır.
         */
        post: operations["geri_al_api_veri_duzeltme_geri_al_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/kayit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Kayit */
        get: operations["kayit_api_veri_duzeltme_kayit_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/benzer": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Benzer */
        get: operations["benzer_api_veri_duzeltme_benzer_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/benzer/onizleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Benzer Onizleme
         * @description Etki önizlemesi — veri YAZILMAZ (birleştirme kopya işlemde denenir, geri alınır).
         */
        post: operations["benzer_onizleme_api_veri_duzeltme_benzer_onizleme_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/benzer/birlestir": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Benzer Birlestir */
        post: operations["benzer_birlestir_api_veri_duzeltme_benzer_birlestir_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/benzer/ayri": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Benzer Ayri
         * @description "Bunlar farklı" — küme kalıcı kapanır; Kayıt sekmesinden geri açılır.
         */
        post: operations["benzer_ayri_api_veri_duzeltme_benzer_ayri_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/veri-duzeltme/benzer/ayri/{ayri_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Benzer Ayri Ac */
        delete: operations["benzer_ayri_ac_api_veri_duzeltme_benzer_ayri__ayri_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ekip/ozet": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Ekip Ozeti */
        get: operations["ekip_ozeti_api_ekip_ozet_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ekip/kisi/{kisi_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Kisi Detayi */
        get: operations["kisi_detayi_api_ekip_kisi__kisi_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ekip/onay-zinciri": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Onay Zinciri */
        get: operations["onay_zinciri_api_ekip_onay_zinciri_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ekip/kisi-esleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Kisi Esleme */
        get: operations["kisi_esleme_api_ekip_kisi_esleme_get"];
        put?: never;
        /** Kisi Birlestir */
        post: operations["kisi_birlestir_api_ekip_kisi_esleme_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ekip/kisi-esleme/kod": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Kisi Kodlari */
        post: operations["kisi_kodlari_api_ekip_kisi_esleme_kod_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ekip/kisi-esleme/{grup_id}/geri-al": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Kisi Birlestirme Geri Al */
        post: operations["kisi_birlestirme_geri_al_api_ekip_kisi_esleme__grup_id__geri_al_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ekip/ayar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Ekip Ayari */
        get: operations["ekip_ayari_api_ekip_ayar_get"];
        put?: never;
        /** Ekip Ayari Yaz */
        post: operations["ekip_ayari_yaz_api_ekip_ayar_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/yonetici/birlestirme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Yonetici Birlestirme */
        get: operations["yonetici_birlestirme_api_yonetici_birlestirme_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/yonetici/kural-disi": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Yonetici Kural Disi */
        get: operations["yonetici_kural_disi_api_yonetici_kural_disi_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/yonetici/seri-onay": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Yonetici Seri Onay */
        get: operations["yonetici_seri_onay_api_yonetici_seri_onay_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/yonetici/pazarlik/{supplier_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Yonetici Pazarlik */
        get: operations["yonetici_pazarlik_api_yonetici_pazarlik__supplier_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/yonetici/kategori/{category_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Yonetici Kategori */
        get: operations["yonetici_kategori_api_yonetici_kategori__category_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/yonetici/secenekler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Yonetici Secenekler */
        get: operations["yonetici_secenekler_api_yonetici_secenekler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ara": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Ara */
        get: operations["ara_api_ara_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/talepler/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Talepler
         * @description Talepler listesi (Mesaj 30 karar 12): sayfalı, sıralı, aranır; durum (Siparişe döndü / Bekliyor), bağlı sipariş,
         *     bekleme gün. Kurallar `basis.kural`'da. Tur 49-Y2: sütun kuralı talepleri BÜTÜNÜYLE kapatıyorsa "0 talep" iddia
         *     edilmez — total None + `kapsam_disi` (Teklifler ile aynı; Tur 5 F sessiz boşluk yasak).
         */
        get: operations["list_talepler_api_talepler__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/talepler/{req_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Talep */
        get: operations["get_talep_api_talepler__req_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/tablolar/{tablo}/sutunlar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Sutunlar
         * @description Sütun kataloğu: standart + serbest alanlar (`alan:<anahtar>`, dosyadaki başlık adıyla) + hesaplananlar.
         *     `veri_yok`: görünür veride hiç dolu değeri yok (huni soluk, filtrelenmez). Denetim: eylem/kullanici/basarili/
         *     baslangic/bitis = /api/settings/denetim'in eski süzgeci (aynı WHERE); diğer tablolarda yok sayılır.
         */
        get: operations["sutunlar_api_tablolar__tablo__sutunlar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/tablolar/{tablo}/degerler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Degerler
         * @description Sütunun değer listesi: en sık önce, ≤200; sayılar Süzgeç (yıl/firma/alan süzgeci) + DİĞER tablo filtreleri
         *     uygulanmış (kendi sütunu hariç). Sayı/para sütununda aralık bilgisi (min/max/çeyrekler/eşikler).
         *     Ekranın tablo dışı süzgeci (B5): tasarruf `currency` (/api/quotes/savings ile aynı); denetim eylem/kullanici/
         *     basarili/baslangic/bitis (/api/settings/denetim ile aynı WHERE); ürünler `bas`/`bit` tarih aralığı (Tur 39 U2,
         *     /api/products/ ile aynı; geçersizi 400). Başka tabloda yok sayılır.
         */
        get: operations["degerler_api_tablolar__tablo__degerler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/tablolar/{tablo}/varsayilan-gorunum": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Varsayilan Gorunum
         * @description Açılışta uygulanacak görünüm: kişisel varsayılan (kendi görünümüm, varsayilan=true), yoksa profilimin
         *     yönetici tarafından atanmış varsayılanı, yoksa null. Başkasının görünümü OKUYANIN kapsamıyla ayıklanır.
         */
        get: operations["varsayilan_gorunum_api_tablolar__tablo__varsayilan_gorunum_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/tablolar/{tablo}/profil-varsayilan": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Profil Varsayilan
         * @description Yönetici: profil için tablo varsayılan görünümü (m30 açık soru 3 — KAPI cevabı). Görünüm yöneticinin KENDİ
         *     görünümü olmalı; profil başına tablo başına tek varsayılan (öncekinden kaldırılır). gorunum_id null = kaldır.
         *     Görünüm yetki taşımaz: profil üyesi kendi kapsamıyla görür; kapsamında geçmeyen değer koşulu ayıklanır.
         */
        put: operations["profil_varsayilan_api_tablolar__tablo__profil_varsayilan_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/acik-siparisler/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Acik Siparisler Ozeti
         * @description Dört kuyruk sayacı (aynı zamanda sekme) + tek "açık" tanımı satırı (açık / hiç gelmedi / eksik · onay yok).
         */
        get: operations["acik_siparisler_ozeti_api_acik_siparisler__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/acik-siparisler/kirilim": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Acik Siparisler Kirilimi
         * @description Tur 48-R: kuyruk sayaçları kırılım başına (hazır rapor "Açık siparişler"). Satınalmacı kırılımı kişi bazlı veridir:
         *     profilde `ekip.kisi` yoksa 403 (Ekip ekranının kişi kuralı).
         */
        get: operations["acik_siparisler_kirilimi_api_acik_siparisler_kirilim_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/acik-siparisler/liste": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Acik Siparisler Listesi
         * @description Kuyruk listesi (sayfalı). Toplamlar (`toplam`, `tutar_try`, `gruplar`, `plan`) listenin TAMAMINDAN (tablo
         *     filtresi dahil); `tablo_ozet` = filtreli / filtresiz satır sayısı.
         */
        get: operations["acik_siparisler_listesi_api_acik_siparisler_liste_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/acik-siparisler/tablo/sutunlar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Acik Tablo Katalogu
         * @description Kalem kataloğu (GET /api/tablolar/kalemler/sutunlar ile AYNI biçim); `veri_yok` yalnız bu kuyruğun kalemlerinden.
         */
        get: operations["acik_tablo_katalogu_api_acik_siparisler_tablo_sutunlar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/acik-siparisler/tablo/degerler": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Acik Tablo Degerleri
         * @description Kalem kataloğu sütununun değer listesi (GET /api/tablolar/kalemler/degerler biçimi) — YALNIZ bu kuyruğun
         *     kalemlerinden; diğer tf'ler (kalem + `kuyruk_`) uygulanmış, kendi sütunu hariç. Kuyruk sütunu → 400 (liste ucu
         *     `deger_sutun`).
         */
        get: operations["acik_tablo_degerleri_api_acik_siparisler_tablo_degerler_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/acik-siparisler/excel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Acik Siparisler Excel
         * @description Açık kuyruğun TAMAMI → Excel (ekran sütunları; mevcut ekran Excel kalıbı — Dayanak sayfası + denetim kaydı).
         */
        get: operations["acik_siparisler_excel_api_acik_siparisler_excel_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ayarlar/kurallar": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Kurallar
         * @description Hesap kuralları listesi (salt okur). Zamanlar audit_log.ts = UTC (denetim kaydıyla aynı).
         */
        get: operations["get_kurallar_api_ayarlar_kurallar_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ayarlar/bekleyen": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Bekleyen */
        get: operations["get_bekleyen_api_ayarlar_bekleyen_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ayarlar/haric-tutma": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Haric Kurallari
         * @description Etkin kurallar önce, sonra geri alınanlar (tarihçe, soluk). Boşsa `kurallar: []` + `bos` metni (Ekle eylemi).
         */
        get: operations["haric_kurallari_api_ayarlar_haric_tutma_get"];
        put?: never;
        /**
         * Haric Kurali Ekle
         * @description Ayarlar › Ekle: ürün ya da kalem için kalıcı kural (aynı doğrulama ve denetim yolu raporun Kalıcı kural seçimiyle).
         */
        post: operations["haric_kurali_ekle_api_ayarlar_haric_tutma_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ayarlar/haric-tutma/onizleme": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Haric Kurali Onizleme
         * @description Tur 65-B: Ekle önizlemesi — YAZMAZ, denetim kaydı yok. Kural kaydedilmeden önce → sonra: fiyat / tasarruf
         *     hesabına giren kalemler (tüm veri, iptal dışı; etkin kurallar iki tarafta da dışarıda) bu kural eklenince ne olur.
         *     `fark` = önce − sonra (kalem = etkilenen satır, sipariş yalnız bütün kalemleri çıkınca düşer, TL tutar). Kalem
         *     kuralı kalemin kendi kimliğiyle eşleşir (firma yok sayılır — `_kurallari_yaz` ile aynı); ürün kuralı firma_id ile
         *     daralır. Hedef zaten etkin kuraldaysa fark 0 ve `zaten_kural` True (Kuralı ekle 409 verir).
         */
        post: operations["haric_kurali_onizleme_api_ayarlar_haric_tutma_onizleme_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ayarlar/haric-tutma/{kural_id}/etki": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Haric Kurali Etki
         * @description Geri al onay penceresinin erişim satırı — yazmaz.
         */
        get: operations["haric_kurali_etki_api_ayarlar_haric_tutma__kural_id__etki_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ayarlar/haric-tutma/{kural_id}/geri-al": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Haric Kurali Geri Al
         * @description Kuralı geri al: SİLİNMEZ (tarihçe). Cevap etkilenen rapor/analiz sayısını döner.
         */
        post: operations["haric_kurali_geri_al_api_ayarlar_haric_tutma__kural_id__geri_al_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/surum": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Surum Ucu
         * @description Tur 94-A: "Hakkında" penceresi — ürün adı, sürüm, paketin kaynak SHA'sı (SURUM.txt yoksa null). Oturum zorunlu.
         */
        get: operations["surum_ucu_api_surum_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** AraCekmece */
        AraCekmece: {
            /** Kind */
            kind: string;
            /** Id */
            id: number;
        };
        /** AraEtiket */
        AraEtiket: {
            /** Tur */
            tur: string;
            /** Ad */
            ad: string;
            /** Yazimlar */
            yazimlar: string[];
        };
        /** AraGrup */
        AraGrup: {
            /** Tur */
            tur: string;
            /** Ad */
            ad: string;
            /** Toplam */
            toplam: number;
            /** Sonuclar */
            sonuclar: components["schemas"]["AraSonuc"][];
            tumu?: components["schemas"]["AraTumu"] | null;
            /** Suzgecli */
            suzgecli: boolean;
        };
        /** AraHedef */
        AraHedef: {
            cekmece?: components["schemas"]["AraCekmece"] | null;
            /** Rota */
            rota?: string | null;
            /** Sorgu */
            sorgu?: {
                [key: string]: string;
            } | null;
        };
        /** AraOneri */
        AraOneri: {
            /** Tur */
            tur: string;
            /** Ad */
            ad: string;
            /** Yazim */
            yazim: string;
        };
        /** AraParca */
        AraParca: {
            /** Metin */
            metin: string;
            /** Vurgu */
            vurgu: boolean;
        };
        /** AraSonuc */
        AraSonuc: {
            /** Kimlik */
            kimlik: number | string;
            /** Baslik */
            baslik?: string | null;
            /** Alt */
            alt?: string | null;
            /**
             * Parcalar
             * @default []
             */
            parcalar: components["schemas"]["AraParca"][];
            hedef: components["schemas"]["AraHedef"];
            /** Firma Kodu */
            firma_kodu?: string | null;
            /** Tesis Id */
            tesis_id?: number | null;
            /** Tesis Durumu */
            tesis_durumu?: string | null;
            /** Tesis */
            tesis?: string | null;
            /** Siparis Tipi */
            siparis_tipi?: string | null;
        };
        /** AraTerim */
        AraTerim: {
            /** Ham */
            ham: string;
            /** Etiket */
            etiket?: string | null;
            /** Etiket Ad */
            etiket_ad?: string | null;
            /** Etiket Ham */
            etiket_ham?: string | null;
            /** Deger */
            deger: string;
            /** Katli */
            katli: string;
            /** Yok Sayildi */
            yok_sayildi: boolean;
        };
        /** AraTumu */
        AraTumu: {
            /** Rota */
            rota: string;
            /** Sorgu */
            sorgu: {
                [key: string]: string;
            };
        };
        /** AraYaniti */
        AraYaniti: {
            /** Q */
            q: string;
            /** Terimler */
            terimler: components["schemas"]["AraTerim"][];
            /** Gruplar */
            gruplar: components["schemas"]["AraGrup"][];
            /** Oneriler */
            oneriler: components["schemas"]["AraOneri"][];
            /** Etiketler */
            etiketler: components["schemas"]["AraEtiket"][];
        };
        /** AyNoktasi */
        AyNoktasi: {
            /** Ay */
            ay: string;
            /** Adet */
            adet: number;
            /** Tutar Tl */
            tutar_tl?: number | null;
        };
        /**
         * AyarYaniti
         * @description Tur 35-A: anlamsız `roller` alanı (kullanıcı rolleri; kişi izni artık profilin `ekip.kisi` anahtarı) kaldırıldı.
         */
        AyarYaniti: {
            ayar: components["schemas"]["EkipAyar"];
            /** Aciklama */
            aciklama: {
                [key: string]: string;
            };
        };
        /** AyriGirdi */
        AyriGirdi: {
            /** Varlik */
            varlik: string;
            /** Ids */
            ids: number[];
        };
        /** BirlestirGirdi */
        BirlestirGirdi: {
            /** Kanonik */
            kanonik: string;
            /** Yazimlar */
            yazimlar: string[];
        };
        /** BirlestirSonucu */
        BirlestirSonucu: {
            grup: components["schemas"]["EslemeGrubu"];
            /** Etkilenen Kayit */
            etkilenen_kayit: number;
        };
        /** Body_apply_api_import_apply_post */
        Body_apply_api_import_apply_post: {
            /**
             * File
             * Format: binary
             */
            file: string;
            /**
             * Mapping Json
             * @default
             */
            mapping_json: string;
            /**
             * Data Type
             * @default
             */
            data_type: string;
            /** Header Row */
            header_row?: number | null;
            /**
             * Skip Rows
             * @default 0
             */
            skip_rows: number;
            /**
             * Mode
             * @default merge
             */
            mode: string;
            /**
             * Rates Json
             * @default
             */
            rates_json: string;
            /**
             * Match Key
             * @default order_no
             */
            match_key: string;
            /**
             * Dry Run
             * @default false
             */
            dry_run: boolean;
            /**
             * Store Unmapped
             * @default true
             */
            store_unmapped: boolean;
            /**
             * Sheet
             * @default
             */
            sheet: string;
            /**
             * Baslik Satir Sayisi
             * @default 1
             */
            baslik_satir_sayisi: number;
            /**
             * Ayikla Json
             * @default
             */
            ayikla_json: string;
            /** Sablon Id */
            sablon_id?: number | null;
            /**
             * Reddedilen Json
             * @default
             */
            reddedilen_json: string;
            /**
             * Gerekce
             * @default
             */
            gerekce: string;
            /** Baslik Yok */
            baslik_yok?: boolean | null;
            /**
             * Replace Onay
             * @default false
             */
            replace_onay: boolean;
            /** Yukleme */
            yukleme?: string | null;
        };
        /** Body_paket_dosya_ekle_api_import_paket__paket__dosya_post */
        Body_paket_dosya_ekle_api_import_paket__paket__dosya_post: {
            /** Files */
            files: string[];
        };
        /** Body_paket_olustur_api_import_paket_post */
        Body_paket_olustur_api_import_paket_post: {
            /** Files */
            files: string[];
        };
        /** Body_preview_api_import_preview_post */
        Body_preview_api_import_preview_post: {
            /** File */
            file?: string | null;
            /**
             * Sheet
             * @default
             */
            sheet: string;
            /**
             * Otomatik Baslik
             * @default false
             */
            otomatik_baslik: boolean;
            /** Header Row */
            header_row?: number | null;
            /** Baslik Yok */
            baslik_yok?: boolean | null;
            /** Yukleme */
            yukleme?: string | null;
        };
        /** BosDurum */
        BosDurum: {
            /** Gerekli Alan */
            gerekli_alan: string;
            /** Neden */
            neden: string;
        };
        /**
         * DonguAyNoktasi
         * @description Tur 37-A: ayın döngü süresi medyanı (gün) + n = o ayda süresi hesaplanan kayıt; kayıt yoksa gun None (0 değil).
         */
        DonguAyNoktasi: {
            /** Ay */
            ay: string;
            /** Gun */
            gun?: number | null;
            /** N */
            n: number;
        };
        /**
         * EkipAyNoktasi
         * @description Tur 36-D: ayın ekip medyanı (kapsamdaki, az verili olmayan kişiler); kişi yoksa None.
         */
        EkipAyNoktasi: {
            /** Ay */
            ay: string;
            /** Adet */
            adet?: number | null;
            /** Tutar Tl */
            tutar_tl?: number | null;
        };
        /** EkipAyar */
        EkipAyar: {
            /** Az Veri Esik */
            az_veri_esik: number;
            /** Ekip Esik */
            ekip_esik: number;
            /** Portfoy Fark Pct */
            portfoy_fark_pct: number;
            /** Toplu Onay Adet */
            toplu_onay_adet: number;
            /** Yavas Gun */
            yavas_gun: number;
            /** Yavas Tutar Mn Tl */
            yavas_tutar_mn_tl: number;
            /** Mukerrer Gun */
            mukerrer_gun: number;
        };
        /** EkipOzeti */
        EkipOzeti: {
            /**
             * Rol
             * @enum {string}
             */
            rol: "satinalmaci" | "talepci" | "onayci";
            /** Rol Etiket */
            rol_etiket: string;
            /** Veri Var */
            veri_var: boolean;
            bos_durum?: components["schemas"]["BosDurum"] | null;
            kapsam: components["schemas"]["RolKapsami"];
            /** Kapsam Uyari */
            kapsam_uyari?: string | null;
            /** Kapsam Esik Pct */
            kapsam_esik_pct: number;
            ekip: components["schemas"]["EkipToplami"];
            /** Kpi Tanimlari */
            kpi_tanimlari: components["schemas"]["KpiTanim"][];
            esikler: components["schemas"]["EkipAyar"];
            /** Olasi Tekrar */
            olasi_tekrar: number;
            /** Sparkline Aylari */
            sparkline_aylari: string[];
            /** Kisi Izni */
            kisi_izni: boolean;
            /** Kisiler */
            kisiler: components["schemas"]["KisiSatiri"][];
            /** Kilit Notu */
            kilit_notu?: string | null;
            /** Goodhart */
            goodhart: string;
            /** Varsayilan Siralama */
            varsayilan_siralama: string;
            /**
             * Suzgec Uygulanmadi
             * @default []
             */
            suzgec_uygulanmadi: string[];
            /** Suzgec Notu */
            suzgec_notu?: string | null;
        };
        /** EkipToplami */
        EkipToplami: {
            /** Kisi Sayisi */
            kisi_sayisi?: number | null;
            /** Hacim Adet */
            hacim_adet?: number | null;
            /** Hacim Tutar Tl */
            hacim_tutar_tl?: number | null;
            /** Medyanlar */
            medyanlar: {
                [key: string]: number | null;
            };
            /** Medyan Cizgisi */
            medyan_cizgisi: boolean;
            /** Medyan Kisi */
            medyan_kisi: number;
            /** Hacim Tanimi */
            hacim_tanimi: string;
        };
        /** EslemeGrubu */
        EslemeGrubu: {
            /** Id */
            id: string;
            /** Kanonik */
            kanonik: string;
            /** Anahtarlar */
            anahtarlar: string[];
            /** Yazimlar */
            yazimlar: string[];
            /** Zaman */
            zaman?: string | null;
            /** Kullanici */
            kullanici?: string | null;
            /** Geri Alindi */
            geri_alindi: boolean;
            /** Geri Alma Zamani */
            geri_alma_zamani?: string | null;
            /**
             * Etkilenen Kayit
             * @default 0
             */
            etkilenen_kayit: number;
        };
        /** EslemeKisisi */
        EslemeKisisi: {
            /** Kisi Id */
            kisi_id: string;
            /** Ad */
            ad: string;
            /** Roller */
            roller: {
                [key: string]: number;
            };
            /** Kayit */
            kayit: number;
            /** Iki Rolde */
            iki_rolde: boolean;
        };
        /** EylemGovdesi */
        EylemGovdesi: {
            /** Kural */
            kural: string;
            /**
             * Eylem
             * @enum {string}
             */
            eylem: "isaretle" | "isareti_kaldir" | "ata" | "kapat" | "yeniden_ac";
            /** Atanan Id */
            atanan_id?: number | null;
            /** Neden */
            neden?: ("beklenen" | "veri_hatasi" | "incelendi_islem_yok") | null;
        };
        /** GeriAlGirdi */
        GeriAlGirdi: {
            /** Degisiklik Id */
            degisiklik_id?: number | null;
            /** Grup Id */
            grup_id?: string | null;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HaricBody */
        HaricBody: {
            /** Duzey */
            duzey: string;
            /** Hedefler */
            hedefler: unknown[];
            /** Neden */
            neden: string;
            /** Aciklama */
            aciklama: string;
            /**
             * Kapsam
             * @default rapor
             */
            kapsam: string;
            /** Firma Id */
            firma_id?: number | null;
        };
        /** HaricNotBody */
        HaricNotBody: {
            /** Gizli */
            gizli: boolean;
        };
        /** HazirHaricBody */
        HazirHaricBody: {
            /** Duzey */
            duzey: string;
            /** Hedefler */
            hedefler: unknown[];
            /** Neden */
            neden: string;
            /** Aciklama */
            aciklama: string;
            /**
             * Kapsam
             * @default rapor
             */
            kapsam: string;
            /** Firma Id */
            firma_id?: number | null;
            /** Rapor Adi */
            rapor_adi?: string | null;
            /** Year */
            year?: number | null;
            /** Company Id */
            company_id?: number | null;
            /**
             * F
             * @default []
             */
            f: string[];
            /** Bas */
            bas?: string | null;
            /** Bit */
            bit?: string | null;
        };
        /** IsSatiri */
        IsSatiri: {
            /**
             * Tur
             * @enum {string}
             */
            tur: "siparis" | "talep";
            /** Kimlik */
            kimlik: number;
            /** No */
            no?: string | null;
            /** Tarih */
            tarih?: string | null;
            /** Firma Id */
            firma_id: number;
            /** Tesis Id */
            tesis_id?: number | null;
            /** Tesis Durumu */
            tesis_durumu?: string | null;
            /** Tesis */
            tesis?: string | null;
            /** Tutar Tl */
            tutar_tl?: number | null;
            /** Tedarikci */
            tedarikci?: string | null;
            /** Tedarikci Id */
            tedarikci_id?: number | null;
            /** Kademe */
            kademe?: number | null;
            /** Gun */
            gun?: number | null;
            /** Siparise Donustu */
            siparise_donustu?: boolean | null;
        };
        /** IslerSekmesi */
        IslerSekmesi: {
            /** Satirlar */
            satirlar: components["schemas"]["IsSatiri"][];
            /** Toplam */
            toplam: number;
            /** Sayfa */
            sayfa: number;
            /** Sayfa Boyu */
            sayfa_boyu: number;
        };
        /** KademeSuresi */
        KademeSuresi: {
            /** Kademe */
            kademe: number;
            /** Onay */
            onay: number;
            /** N */
            n: number;
            /** Medyan Gun */
            medyan_gun?: number | null;
            /** Ortalama Gun */
            ortalama_gun?: number | null;
        };
        /**
         * KademeTesisi
         * @description Tur 77: kademe satırının tesis kovası (tek tesisli başlık tesisine, karışık başlık `Karışık`, tesissiz atanmamış).
         */
        KademeTesisi: {
            /** Tesis Id */
            tesis_id?: number | null;
            /** Tesis */
            tesis?: string | null;
            /** Onay */
            onay: number;
            /** N */
            n: number;
            /** Medyan Gun */
            medyan_gun?: number | null;
            /** Ortalama Gun */
            ortalama_gun?: number | null;
        };
        /** KapsamDisi */
        KapsamDisi: {
            /** Tur */
            tur: string;
            /** Neden */
            neden: string;
        };
        /** KararGirdi */
        KararGirdi: {
            /** Tablo */
            tablo: string;
            /** Alan */
            alan: string;
            /** Karar */
            karar: string;
            /**
             * Kapsam
             * @default secili
             */
            kapsam: string;
            /** Kayit Ids */
            kayit_ids?: number[] | null;
            /** Deger */
            deger?: unknown | null;
        };
        /**
         * KayitCikarGirdi
         * @description Hangi alanın dolu olacağı listenin türüne bağlı: sahiplik (404) denetiminden SONRA sınanır (422).
         */
        KayitCikarGirdi: {
            /** Kayit Ids */
            kayit_ids?: number[] | null;
            /** Anahtarlar */
            anahtarlar?: string[] | null;
        };
        /** KisiDetayi */
        KisiDetayi: {
            /** Kisi Id */
            kisi_id: string;
            /** Bulundu */
            bulundu: boolean;
            /**
             * Rol
             * @enum {string}
             */
            rol: "satinalmaci" | "talepci" | "onayci";
            /** Ad */
            ad?: string | null;
            /** Yazimlar */
            yazimlar: string[];
            /** Roller */
            roller: {
                [key: string]: number;
            };
            /** Az Veri */
            az_veri?: boolean | null;
            /** N */
            n?: number | null;
            ozet?: components["schemas"]["KisiOzetSekmesi"] | null;
            isler?: components["schemas"]["IslerSekmesi"] | null;
            surec?: components["schemas"]["SurecSekmesi"] | null;
            portfoy?: components["schemas"]["PortfoySekmesi"] | null;
            /** Reference Date */
            reference_date?: string | null;
        };
        /** KisiEslemeEkrani */
        KisiEslemeEkrani: {
            /** Oneriler */
            oneriler: components["schemas"]["Oneri"][];
            /** Olasi Tekrar */
            olasi_tekrar: number;
            /** Gruplar */
            gruplar: components["schemas"]["EslemeGrubu"][];
            /** Kodlar */
            kodlar: {
                [key: string]: string;
            };
            /** Kisiler */
            kisiler: components["schemas"]["EslemeKisisi"][];
            /** Tanim */
            tanim: string;
        };
        /** KisiOzetSekmesi */
        KisiOzetSekmesi: {
            /** Kpi */
            kpi: {
                [key: string]: components["schemas"]["KpiKarsilastirma"];
            };
            /** Trend */
            trend: components["schemas"]["AyNoktasi"][];
            /**
             * Ekip Trend
             * @default []
             */
            ekip_trend: components["schemas"]["EkipAyNoktasi"][];
            /** Ekip Trend Neden */
            ekip_trend_neden?: string | null;
            /** Sparkline Aylari */
            sparkline_aylari: string[];
            /**
             * Dongu Trend
             * @default []
             */
            dongu_trend: components["schemas"]["DonguAyNoktasi"][];
            /**
             * Dongu N
             * @default 0
             */
            dongu_n: number;
            /** Dongu Tanim */
            dongu_tanim?: string | null;
            /** Dongu Neden */
            dongu_neden?: string | null;
            /** Medyan Cizgisi */
            medyan_cizgisi: boolean;
            /** Hacim Adet */
            hacim_adet: number;
            /** Hacim Tutar Tl */
            hacim_tutar_tl?: number | null;
        };
        /** KisiSatiri */
        KisiSatiri: {
            /** Kisi Id */
            kisi_id: string;
            /** Ad */
            ad: string;
            /** N */
            n: number;
            /** Az Veri */
            az_veri: boolean;
            /** Hacim Adet */
            hacim_adet: number;
            /** Siparis Adet */
            siparis_adet?: number | null;
            /** Hacim Tutar Tl */
            hacim_tutar_tl?: number | null;
            /** Kpi */
            kpi: {
                [key: string]: number | null;
            };
            /** Kpi N */
            kpi_n: {
                [key: string]: number;
            };
            /** Medyan Konum */
            medyan_konum: {
                [key: string]: ("ust" | "alt" | "esit") | null;
            };
            /** Sparkline */
            sparkline: components["schemas"]["AyNoktasi"][];
            /** Portfoy Fark Pct */
            portfoy_fark_pct?: number | null;
            /** Portfoy Farki */
            portfoy_farki: boolean;
            /** Diger Roller */
            diger_roller: {
                [key: string]: number;
            };
        };
        /** KodGirdi */
        KodGirdi: {
            /** Kodlar */
            kodlar: {
                [key: string]: string;
            };
        };
        /** KodSonucu */
        KodSonucu: {
            /** Kodlar */
            kodlar: {
                [key: string]: string;
            };
        };
        /** KpiKarsilastirma */
        KpiKarsilastirma: {
            /** Deger */
            deger?: number | null;
            /** N */
            n: number;
            /** Ekip Medyan */
            ekip_medyan?: number | null;
            /** Benzer Medyan */
            benzer_medyan?: number | null;
            /** Konum */
            konum?: ("ust" | "alt" | "esit") | null;
        };
        /** KpiTanim */
        KpiTanim: {
            /** Anahtar */
            anahtar: string;
            /** Ad */
            ad: string;
            /** Birim */
            birim: string;
            /** Tanim */
            tanim: string;
            /** Gerekli Alan */
            gerekli_alan?: string | null;
            /**
             * Durum
             * @enum {string}
             */
            durum: "hesaplandi" | "veri_yok" | "hesaplanmiyor";
        };
        /** KumeGirdi */
        KumeGirdi: {
            /** Varlik */
            varlik: string;
            /** Kalan Id */
            kalan_id: number;
            /** Ids */
            ids: number[];
        };
        /** KuralBody */
        KuralBody: {
            /** Duzey */
            duzey: string;
            /** Hedefler */
            hedefler: unknown[];
            /** Neden */
            neden: string;
            /** Aciklama */
            aciklama: string;
            /** Firma Id */
            firma_id?: number | null;
        };
        /** KuralOnizlemeBody */
        KuralOnizlemeBody: {
            /** Duzey */
            duzey: string;
            /** Hedefler */
            hedefler: unknown[];
            /** Firma Id */
            firma_id?: number | null;
        };
        /**
         * ListeAdGirdi
         * @description Yeniden adlandırma (Tur 18E4). Fazla alan yok sayılır: sahiplik denetimi (404) doğrulamadan önce gelmeli ki
         *     başkasının listesine yazma denemesi her gövdeyle AYNI yanıtı alsın (detektör).
         */
        ListeAdGirdi: {
            /** Ad */
            ad: string;
        };
        /** ListeGirdi */
        ListeGirdi: {
            /** Ad */
            ad: string;
            /** Tur */
            tur: string;
            /** Kayit Ids */
            kayit_ids?: number[] | null;
            /** Anahtarlar */
            anahtarlar?: string[] | null;
        };
        /** OnayAkisi */
        OnayAkisi: {
            /** Durum */
            durum: string;
            /** Kademeler */
            kademeler: components["schemas"]["app__routers__orders__OnayKademesi"][];
            /** Ayristirilamadi */
            ayristirilamadi: number;
            /** Ham Metin */
            ham_metin: string | null;
            /** En Uzun Kademe */
            en_uzun_kademe: number | null;
            /** Toplam Gun */
            toplam_gun: number | null;
            /** Bekleyen */
            bekleyen: number;
            /** Uzun Bekleme Esik Gun */
            uzun_bekleme_esik_gun: number;
            /** Veri Tarihi */
            veri_tarihi: string | null;
            /** Tanim */
            tanim: string;
        };
        /** OnayZinciri */
        OnayZinciri: {
            /**
             * Veri Var
             * @default true
             */
            veri_var: boolean;
            bos_durum?: components["schemas"]["BosDurum"] | null;
            /** Kademeler */
            kademeler: components["schemas"]["app__routers__ekip__OnayKademesi"][];
            /** En Uzun Kademe */
            en_uzun_kademe?: number | null;
            /** Uzunluk Dagilimi */
            uzunluk_dagilimi: components["schemas"]["UzunlukDilimi"][];
            /** Uctan Uca Medyan Gun */
            uctan_uca_medyan_gun?: number | null;
            /** Uctan Uca N */
            uctan_uca_n: number;
            /** Zincirli Siparis */
            zincirli_siparis: number;
            /** Ayristirilamadi */
            ayristirilamadi: number;
            /** Negatif Sure */
            negatif_sure: number;
            /** Onceki Onaysiz */
            onceki_onaysiz: number;
            /** Siparis Tarihsiz */
            siparis_tarihsiz: number;
            /** Bekleyen Kademe */
            bekleyen_kademe: number;
            /**
             * Aykiri
             * @default 0
             */
            aykiri: number;
            uzun_bekleyen_acik: components["schemas"]["UzunBekleyen"];
            /** Tanim */
            tanim: string;
        };
        /** Oneri */
        Oneri: {
            /**
             * Tur
             * @enum {string}
             */
            tur: "ayni_anahtar" | "harf_katlama" | "duzenleme" | "bas_harf_soyad" | "kisaltma" | "bitisik";
            /** Otomatik */
            otomatik: boolean;
            /** Guven */
            guven: number;
            /** Anahtarlar */
            anahtarlar: string[];
            /** Yazimlar */
            yazimlar: string[];
            /** Kayit */
            kayit: number;
            /** Neden */
            neden: string;
            /**
             * Belirsiz
             * @default false
             */
            belirsiz: boolean;
        };
        /** PaketKaynakUygula */
        PaketKaynakUygula: {
            /** Kaynak */
            kaynak: string;
            /** Veri Turu */
            veri_turu: string;
            /** Mapping */
            mapping: {
                [key: string]: number | null;
            };
            /**
             * Mode
             * @default merge
             */
            mode: string;
            /**
             * Replace Onay
             * @default false
             */
            replace_onay: boolean;
            /**
             * Gerekce
             * @default
             */
            gerekce: string;
            /** Sablon Id */
            sablon_id?: number | null;
            /** Reddedilen */
            reddedilen?: {
                [key: string]: number | null;
            };
            /** Rates */
            rates?: {
                [key: string]: number;
            };
            /**
             * Match Key
             * @default order_no
             */
            match_key: string;
            /**
             * Store Unmapped
             * @default true
             */
            store_unmapped: boolean;
            /** Baslik Yok */
            baslik_yok?: boolean | null;
            /** Header Row */
            header_row?: number | null;
            /** Baslik Satir Sayisi */
            baslik_satir_sayisi?: number | null;
            /** Ayikla */
            ayikla?: number[] | null;
            /**
             * Skip Rows
             * @default 0
             */
            skip_rows: number;
            /** Mukerrer Secim */
            mukerrer_secim?: string | null;
        };
        /**
         * PaketTurUygula
         * @description Tur 21A: TÜR kararı — eşleme bir kez verilir, türün sütunları uyan tüm kaynaklarına yayılır (her biri yine ayrı
         *     yükleme kaydı). `kaynaklar` verilmezse türün son önizlemedeki uyumlu kaynaklarının hepsi; `cikar` hariç tutulur;
         *     istekte ayrıca `kaynaklar[]` ile (ayrı eşlenen) gelen kaynak tür kararından düşer.
         */
        PaketTurUygula: {
            /** Veri Turu */
            veri_turu: string;
            /** Mapping */
            mapping: {
                [key: string]: number | null;
            };
            /** Kaynaklar */
            kaynaklar?: string[] | null;
            /** Cikar */
            cikar?: string[];
            /**
             * Mode
             * @default merge
             */
            mode: string;
            /**
             * Replace Onay
             * @default false
             */
            replace_onay: boolean;
            /**
             * Gerekce
             * @default
             */
            gerekce: string;
            /** Sablon Id */
            sablon_id?: number | null;
            /** Reddedilen */
            reddedilen?: {
                [key: string]: number | null;
            };
            /** Rates */
            rates?: {
                [key: string]: number;
            };
            /**
             * Match Key
             * @default order_no
             */
            match_key: string;
            /**
             * Store Unmapped
             * @default true
             */
            store_unmapped: boolean;
            /**
             * Mukerrer Secim
             * @default guncelle
             */
            mukerrer_secim: string;
        };
        /** PaketUygula */
        PaketUygula: {
            /** Kaynaklar */
            kaynaklar?: components["schemas"]["PaketKaynakUygula"][];
            /** Turler */
            turler?: components["schemas"]["PaketTurUygula"][];
            /**
             * Dry Run
             * @default false
             */
            dry_run: boolean;
        };
        /** PanoIstek */
        PanoIstek: {
            /** Metin */
            metin: string;
            /** Ilk Satir Baslik */
            ilk_satir_baslik?: boolean | null;
            /** Basliklar */
            basliklar?: string[] | null;
            /** Binlik Nokta */
            binlik_nokta?: boolean | null;
        };
        /** PanoUygula */
        PanoUygula: {
            /** Metin */
            metin: string;
            /** Ilk Satir Baslik */
            ilk_satir_baslik?: boolean | null;
            /** Basliklar */
            basliklar?: string[] | null;
            /** Binlik Nokta */
            binlik_nokta?: boolean | null;
            /** Data Type */
            data_type: string;
            /** Sablon Id */
            sablon_id?: number | null;
            /** Reddedilen */
            reddedilen?: {
                [key: string]: number | null;
            };
            /** Mapping */
            mapping?: {
                [key: string]: number | null;
            };
            /**
             * Skip Rows
             * @default 0
             */
            skip_rows: number;
            /**
             * Mode
             * @default merge
             */
            mode: string;
            /** Rates */
            rates?: {
                [key: string]: number;
            };
            /**
             * Match Key
             * @default order_no
             */
            match_key: string;
            /**
             * Dry Run
             * @default false
             */
            dry_run: boolean;
            /**
             * Store Unmapped
             * @default true
             */
            store_unmapped: boolean;
            /**
             * Gerekce
             * @default
             */
            gerekce: string;
            /**
             * Replace Onay
             * @default false
             */
            replace_onay: boolean;
        };
        /** PaylasimBody */
        PaylasimBody: {
            /** Hedefler */
            hedefler: unknown[];
            /** Yeniden */
            yeniden?: number[] | null;
        };
        /** PortfoyGrubu */
        PortfoyGrubu: {
            /** Grup */
            grup: string;
            /** Deger */
            deger: number;
            /** Pay Pct */
            pay_pct?: number | null;
            /** Ekip Pay Pct */
            ekip_pay_pct?: number | null;
        };
        /** PortfoySekmesi */
        PortfoySekmesi: {
            /** Birim */
            birim: string;
            /** Gruplar */
            gruplar: components["schemas"]["PortfoyGrubu"][];
            /** Tedarikciler */
            tedarikciler: components["schemas"]["PortfoyTedarikci"][];
            /**
             * Tedarikci Toplam
             * @default 0
             */
            tedarikci_toplam: number;
            /** Fark Pct */
            fark_pct?: number | null;
            /** Esik Pct */
            esik_pct: number;
            /** Portfoy Farki */
            portfoy_farki: boolean;
            /** Benzer Kisi Sayisi */
            benzer_kisi_sayisi: number;
            /** Tanim */
            tanim: string;
        };
        /** PortfoyTedarikci */
        PortfoyTedarikci: {
            /** Tedarikci */
            tedarikci: string;
            /** Tedarikci Id */
            tedarikci_id?: number | null;
            /** Tutar Tl */
            tutar_tl: number;
            /** Pay Pct */
            pay_pct?: number | null;
        };
        /** ProfilVarsayilan */
        ProfilVarsayilan: {
            /** Profil Id */
            profil_id: number;
            /** Gorunum Id */
            gorunum_id?: number | null;
        };
        /** RaporCreate */
        RaporCreate: {
            /** Name */
            name: string;
            /** Tanim */
            tanim?: {
                [key: string]: unknown;
            } | null;
            /** Hazir */
            hazir?: {
                [key: string]: unknown;
            } | null;
            /**
             * Shared
             * @default false
             */
            shared: boolean;
            /** Kaynak Id */
            kaynak_id?: number | null;
        };
        /** RaporUpdate */
        RaporUpdate: {
            /** Name */
            name?: string | null;
            /** Tanim */
            tanim?: {
                [key: string]: unknown;
            } | null;
            /** Shared */
            shared?: boolean | null;
        };
        /** RolKapsami */
        RolKapsami: {
            /** Alan */
            alan: string;
            /** Birim */
            birim: string;
            /** Toplam */
            toplam: number;
            /** Dolu */
            dolu: number;
            /** Oran Pct */
            oran_pct?: number | null;
            /** Tutar Oran Pct */
            tutar_oran_pct?: number | null;
            /** Ayristirilamadi */
            ayristirilamadi?: number | null;
            /** Negatif Sure */
            negatif_sure?: number | null;
            /** Onceki Onaysiz */
            onceki_onaysiz?: number | null;
            /** Siparis Tarihsiz */
            siparis_tarihsiz?: number | null;
            /** Bekleyen Kademe */
            bekleyen_kademe?: number | null;
            kapsam_disi?: components["schemas"]["KapsamDisi"] | null;
            /** Aykiri */
            aykiri?: number | null;
            /** Eski Alandan */
            eski_alandan?: number | null;
        };
        /** SatirKarari */
        SatirKarari: {
            /** Satir */
            satir: number;
            /** Alan */
            alan?: string | null;
            /** Karar */
            karar: string;
        };
        /** SurecSekmesi */
        SurecSekmesi: {
            /**
             * Tur
             * @enum {string}
             */
            tur: "kademe" | "dongu" | "istenen_sure";
            /** Kisi */
            kisi?: components["schemas"]["KademeSuresi"][] | null;
            /** Ekip */
            ekip?: components["schemas"]["KademeSuresi"][] | null;
            /** Dagilim */
            dagilim?: {
                [key: string]: unknown;
            }[] | null;
            /** Veri Yok */
            veri_yok?: string | null;
        };
        /** SurumYaniti */
        SurumYaniti: {
            /** Ad */
            ad: string;
            /** Surum */
            surum: string;
            /** Kaynak Sha */
            kaynak_sha?: string | null;
        };
        /** TurGeriAl */
        TurGeriAl: {
            /** Veri Turu */
            veri_turu: string;
            /**
             * Uygula
             * @default false
             */
            uygula: boolean;
            /**
             * Onay
             * @default
             */
            onay: string;
            /** Beklenen */
            beklenen?: {
                [key: string]: unknown;
            }[];
        };
        /** UzunBekleyen */
        UzunBekleyen: {
            /** Siparis */
            siparis: number;
            /** Tutar Tl */
            tutar_tl?: number | null;
            /** Gun Esik */
            gun_esik: number;
            /** Tutar Esik Mn Tl */
            tutar_esik_mn_tl: number;
            /** Istisna */
            istisna: boolean;
            /** Veri Tarihi */
            veri_tarihi?: string | null;
        };
        /** UzunlukDilimi */
        UzunlukDilimi: {
            /** Kademe Sayisi */
            kademe_sayisi: number;
            /** Siparis */
            siparis: number;
        };
        /** ValidationError */
        ValidationError: {
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
        /** ViewCreate */
        ViewCreate: {
            /** Name */
            name: string;
            /** Screen */
            screen: string;
            state: components["schemas"]["ViewState"];
            /**
             * Shared
             * @default false
             */
            shared: boolean;
        };
        /**
         * ViewState
         * @description Görünümün taşıdığı durum — URL'deki anahtarların birebir karşılığı.
         */
        ViewState: {
            /** Firma */
            firma?: number | null;
            /** Yil */
            yil?: number | null;
            /** F */
            f?: string[];
            /** Sekme */
            sekme?: string | null;
            /** Tablo */
            tablo?: string | null;
            /** Tf */
            tf?: string[];
            /** Siralama */
            siralama?: string | null;
            /** Sutunlar */
            sutunlar?: string[];
            /**
             * Varsayilan
             * @default false
             */
            varsayilan: boolean;
            /**
             * Yildiz
             * @default false
             */
            yildiz: boolean;
            /**
             * Benim
             * @default false
             */
            benim: boolean;
        };
        /** ViewUpdate */
        ViewUpdate: {
            /** Name */
            name?: string | null;
            state?: components["schemas"]["ViewState"] | null;
            /** Shared */
            shared?: boolean | null;
        };
        /** YenidenEsleIstek */
        YenidenEsleIstek: {
            /** Mapping */
            mapping: {
                [key: string]: number | null;
            };
            /**
             * Dry Run
             * @default true
             */
            dry_run: boolean;
            /** Binlik Nokta */
            binlik_nokta?: boolean | null;
            /**
             * Gerekce
             * @default
             */
            gerekce: string;
        };
        /** ZamanlamaBody */
        ZamanlamaBody: {
            /** Rapor Id */
            rapor_id?: number | null;
            /** Hazir Id */
            hazir_id?: string | null;
            /** Siklik */
            siklik?: string | null;
            /** Gun */
            gun?: number | null;
            /** Saat */
            saat?: string | null;
            /** Kayan Donem */
            kayan_donem?: string | null;
            /** Kapsam */
            kapsam?: {
                [key: string]: unknown;
            } | null;
            /** Aralik */
            aralik?: {
                [key: string]: unknown;
            } | null;
            /** Bicim */
            bicim?: string | null;
            /** Alicilar */
            alicilar?: unknown[] | null;
            /** Veri Yoksa */
            veri_yoksa?: string | null;
            /** Aktif */
            aktif?: boolean | null;
            /** Simdi Gonder */
            simdi_gonder?: boolean | null;
        };
        /** ZenginIstek */
        ZenginIstek: {
            /** Metin */
            metin: string;
            /** Ilk Satir Baslik */
            ilk_satir_baslik?: boolean | null;
            /** Basliklar */
            basliklar?: string[] | null;
            /** Binlik Nokta */
            binlik_nokta?: boolean | null;
            /** Anahtar Tur */
            anahtar_tur?: string | null;
            /** Anahtar Sutun */
            anahtar_sutun?: number | null;
            /** Alanlar */
            alanlar?: {
                [key: string]: string;
            };
            /** Oneri Kabul */
            oneri_kabul?: boolean | number[] | null;
            /** Catismada */
            catismada?: string | components["schemas"]["SatirKarari"][] | null;
        };
        /** ZenginUygula */
        ZenginUygula: {
            /** Metin */
            metin: string;
            /** Ilk Satir Baslik */
            ilk_satir_baslik?: boolean | null;
            /** Basliklar */
            basliklar?: string[] | null;
            /** Binlik Nokta */
            binlik_nokta?: boolean | null;
            /** Anahtar Tur */
            anahtar_tur?: string | null;
            /** Anahtar Sutun */
            anahtar_sutun?: number | null;
            /** Alanlar */
            alanlar?: {
                [key: string]: string;
            };
            /** Oneri Kabul */
            oneri_kabul?: boolean | number[] | null;
            /** Catismada */
            catismada?: string | components["schemas"]["SatirKarari"][] | null;
            /**
             * Dry Run
             * @default false
             */
            dry_run: boolean;
        };
        /** OnayKademesi */
        app__routers__ekip__OnayKademesi: {
            /** Kademe */
            kademe: number;
            /** Onay */
            onay: number;
            /** N */
            n: number;
            /** Medyan Gun */
            medyan_gun?: number | null;
            /** Ortalama Gun */
            ortalama_gun?: number | null;
            /** Tesis Kirilimi */
            tesis_kirilimi?: components["schemas"]["KademeTesisi"][] | null;
        };
        /** OnayKademesi */
        app__routers__orders__OnayKademesi: {
            /** Kademe */
            kademe: number;
            /** Kisi */
            kisi: string | null;
            /** Zaman */
            zaman: string | null;
            /** Durum */
            durum: string;
            /** Gun */
            gun: number | null;
            /** Neden */
            neden: string | null;
            /** Bekleme Gun */
            bekleme_gun: number | null;
            /** Istisna */
            istisna: string | null;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    login_api_auth_login_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    change_password_api_auth_change_password_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    logout_api_auth_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    me_api_auth_me_get: {
        parameters: {
            query?: {
                /** @description Oturum yoklaması (arayüz açılışı): oturum yok/geçersizse 401 yerine 200 {"girisli": false} — başka bilgi yok. Oturum varsa yanıt yoklamasızla AYNI. */
                yokla?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    veri_yetkisi_alanlari_api_auth_veri_yetkisi_alanlar_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_users_api_auth_users_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_user_api_auth_users_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_user_api_auth_users__uid__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                uid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_user_api_auth_users__uid__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                uid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    satinalmaci_adlari_listesi_api_users_satinalmaci_adlari_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ekran_katalogu_api_auth_ekranlar_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_listesi_api_auth_profiller_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_olustur_api_auth_profiller_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_getir_api_auth_profiller__pid__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                pid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_duzenle_api_auth_profiller__pid__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                pid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_sil_api_auth_profiller__pid__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                pid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_kopyala_api_auth_profiller__pid__kopyala_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                pid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                } | null;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kullaniciya_ata_api_auth_users__uid__profil_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                uid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ozel_kapsami_profil_yap_api_auth_users__uid__ozel_kapsam_profil_yap_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                uid: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kapsam_onizleme_api_auth_profiller_kapsam_onizleme_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_onizle_api_auth_profil_onizle_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kullanici_onizle_api_auth_kullanici_onizle_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_onizleme_cik_api_auth_profil_onizle_cik_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kurulum_durumu_api_auth_kurulum_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    kurulum_yap_api_auth_kurulum_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ornek_veri_yukle_api_auth_ornek_veri_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ornek_veri_sil_api_auth_ornek_veri_delete: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_orders_api_orders__get: {
        parameters: {
            query?: {
                company_id?: number | null;
                supplier_id?: number | null;
                order_type?: string | null;
                status?: string | null;
                year?: number | null;
                search?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                page?: number;
                page_size?: number;
                gecikmis?: boolean;
                faturasiz?: boolean;
                tek_kaynak?: boolean;
                ozet?: boolean;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Sütunlar: GET /api/tablolar/siparisler/sutunlar */
                tf?: string[] | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_order_types_api_orders_types_list_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_order_items_api_orders_items_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                supplier_id?: number | null;
                product_id?: number | null;
                currency?: string | null;
                search?: string | null;
                min_sapma?: number | null;
                yon?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                limit?: number;
                offset?: number;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Sütunlar: GET /api/tablolar/kalemler/sutunlar */
                tf?: string[] | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_order_api_orders__order_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_order_process_api_orders__order_id__process_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_tedarikci_gecmisi_api_orders__order_id__tedarikci_gecmisi_get: {
        parameters: {
            query?: {
                offset?: number;
                limit?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_teklif_karsilastirma_api_orders__order_id__teklif_karsilastirma_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_onay_akisi_api_orders__order_id__onay_akisi_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OnayAkisi"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_orders_csv_api_orders_export_csv_get: {
        parameters: {
            query?: {
                company_id?: number | null;
                supplier_id?: number | null;
                order_type?: string | null;
                status?: string | null;
                year?: number | null;
                search?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    orders_overview_api_orders_stats_overview_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_suppliers_api_suppliers__get: {
        parameters: {
            query?: {
                search?: string | null;
                is_group_co?: boolean | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                page?: number;
                page_size?: number;
                sekme?: string | null;
                year?: number | null;
                company_id?: number | null;
                ozet?: boolean;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Sütunlar: GET /api/tablolar/tedarikciler/sutunlar */
                tf?: string[] | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_urunler_api_suppliers__supplier_id__urunler_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                limit?: number;
                offset?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_supplier_api_suppliers__supplier_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_scorecard_api_suppliers__supplier_id__scorecard_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_quotes_api_suppliers__supplier_id__quotes_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                page?: number;
                page_size?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_teklifler_api_suppliers__supplier_id__teklifler_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                sonuc?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                page?: number;
                page_size?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_fiyat_endeksi_api_suppliers__supplier_id__fiyat_endeksi_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_zenginlik_api_suppliers__supplier_id__zenginlik_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_companies_api_analytics_companies_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_tesisler_api_analytics_tesisler_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_kpis_api_analytics_kpis_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    nakliye_api_analytics_nakliye_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                ayrisan?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    monthly_trend_api_analytics_monthly_trend_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    pareto_api_analytics_pareto_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kraljic_api_analytics_kraljic_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_scorecard_all_api_analytics_supplier_scorecard_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_spend_api_analytics_supplier_spend_get: {
        parameters: {
            query?: {
                year?: number | null;
                top?: number;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    sankey_api_analytics_sankey_get: {
        parameters: {
            query?: {
                year?: number | null;
                top_suppliers?: number;
                top_categories?: number;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lead_time_api_analytics_lead_time_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    three_way_match_api_analytics_three_way_match__order_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    risk_analysis_api_analytics_risk_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                limit?: number;
                offset?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    supplier_segments_api_analytics_supplier_segments_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    payment_analysis_api_analytics_payments_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    activity_feed_api_analytics_activity_feed_get: {
        parameters: {
            query?: {
                limit?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    firm_discipline_api_analytics_firm_discipline_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    requestor_activity_api_analytics_requestor_activity_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    veri_tazeligi_api_analytics_veri_tazeligi_get: {
        parameters: {
            query?: {
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    approval_process_api_analytics_approval_process_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    surec_uyum_api_analytics_uyum_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    risky_suppliers_api_analytics_risky_suppliers_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lead_time_karne_api_analytics_lead_time_karne_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    stock_delay_api_analytics_stock_delay_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    category_spend_api_analytics_category_spend_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    product_siparisler_api_analytics_product__product_id__siparisler_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                limit?: number;
                offset?: number;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer (Tur 40 R2) */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                product_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    product_detail_api_analytics_product__product_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer (Tur 40 R2) */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                product_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    breakdown_api_analytics_breakdown_get: {
        parameters: {
            query?: {
                dim?: string;
                measure?: string;
                dim2?: string | null;
                limit?: number;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    teslim_sozu_api_analytics_teslim_sozu_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil) */
                bas?: string | null;
                /** @description Dönem bitişi YYYY-AA-GG (dahil) */
                bit?: string | null;
                /** @description tedarikci | urun | kategori */
                kirilim?: string;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    parcali_alim_api_analytics_parcali_alim_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil) */
                bas?: string | null;
                /** @description Dönem bitişi YYYY-AA-GG (dahil) */
                bit?: string | null;
                /** @description Pencere (gün, 1–365) */
                gun?: number;
                /** @description Pencerede en az sipariş (2–50) */
                en_az?: number;
                /** @description Yalnız bu ürün (ürün çekmecesi) */
                product_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    teslim_durumu_api_analytics_teslim_durumu_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil) */
                bas?: string | null;
                /** @description Dönem bitişi YYYY-AA-GG (dahil) */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    siparis_aliskanligi_api_analytics_siparis_aliskanligi_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil) */
                bas?: string | null;
                /** @description Dönem bitişi YYYY-AA-GG (dahil) */
                bit?: string | null;
                /** @description urun | urun_tedarikci */
                kirilim?: string;
                /** @description Satır (1–5000); özet ve toplam_satir tüm gruplardan */
                limit?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_api_import_preview_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: {
            content: {
                "multipart/form-data": components["schemas"]["Body_preview_api_import_preview_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yukleme_kaldir_api_import_yukleme__belirtec__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                belirtec: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    apply_api_import_apply_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_apply_api_import_apply_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paste_preview_api_import_paste_preview_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PanoIstek"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paste_apply_api_import_paste_apply_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PanoUygula"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    enrich_preview_api_import_enrich_preview_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ZenginIstek"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    enrich_apply_api_import_enrich_apply_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ZenginUygula"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    runs_api_import_runs_get: {
        parameters: {
            query?: {
                sayfa?: number;
                adet?: number;
                tur?: string | null;
                kullanici?: string | null;
                baslangic?: string | null;
                bitis?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    run_detay_api_import_runs__run_id__get: {
        parameters: {
            query?: {
                ozet?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                run_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    run_yenileri_api_import_runs__run_id__yeniler_get: {
        parameters: {
            query?: {
                tur?: "kayit" | "tedarikci";
                sayfa?: number;
                sayfa_boyu?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                run_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yeniden_esle_api_import_runs__run_id__yeniden_esle_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                run_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["YenidenEsleIstek"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_data_types_api_import_data_types_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_template_api_import_template__data_type__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                data_type: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ogrenilen_listele_api_import_ogrenilen_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ogrenilen_sil_api_import_ogrenilen__kayit_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                kayit_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_olustur_api_import_paket_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_paket_olustur_api_import_paket_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_dosya_ekle_api_import_paket__paket__dosya_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                paket: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_paket_dosya_ekle_api_import_paket__paket__dosya_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_getir_api_import_paket__paket__get: {
        parameters: {
            query?: {
                ilerleme?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                paket: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_temizle_api_import_paket__paket__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                paket: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_dosya_kaldir_api_import_paket__paket__dosya__dosya_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                paket: string;
                dosya_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_kaynak_kaldir_api_import_paket__paket__kaynak__kaynak_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                paket: string;
                kaynak_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_uygula_api_import_paket__paket__uygula_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                paket: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PaketUygula"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_kayit_api_import_paket_kayit__kimlik__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                kimlik: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paket_tur_geri_al_api_import_paket_kayit__kimlik__geri_al_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                kimlik: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TurGeriAl"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_yayin_api_settings_yayin_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    put_yayin_api_settings_yayin_put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_denetim_api_settings_denetim_get: {
        parameters: {
            query?: {
                sayfa?: number;
                boyut?: number;
                eylem?: string | null;
                kullanici?: string | null;
                basarili?: boolean | null;
                baslangic?: string | null;
                bitis?: string | null;
                sonuc?: ("basarili" | "basarisiz" | "tamamlanmadi") | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Katalog: /api/tablolar/denetim/sutunlar */
                tf?: string[] | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_sozluk_api_settings_sozluk_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    put_sozluk_api_settings_sozluk_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_sozluk_api_settings_sozluk_sil_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_tesisler_api_settings_tesisler_get: {
        parameters: {
            query?: {
                sayfa?: number;
                boyut?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    put_tesis_api_settings_tesisler__tesis_id__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                tesis_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_grup_vkn_api_settings_grup_vkn_get: {
        parameters: {
            query?: {
                sayfa?: number;
                boyut?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    post_grup_vkn_api_settings_grup_vkn_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_grup_vkn_api_settings_grup_vkn__vkn__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                vkn: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_birim_esleme_api_settings_birim_esleme_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    put_birim_esleme_api_settings_birim_esleme_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_birim_esleme_api_settings_birim_esleme_sil_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    nakliye_oneri_api_settings_nakliye_oneri_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    nakliye_onizle_api_settings_nakliye_onizle_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    nakliye_kural_api_settings_nakliye_kural_put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_settings_api_settings__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    set_setting_api_settings__key__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                key: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_templates_api_settings_templates_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    save_template_api_settings_templates_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_template_api_settings_templates__template_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                template_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    veri_durum_api_settings_veri_durum_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    veri_sayim_api_settings_veri_sayim_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    veri_uygula_api_settings_veri_uygula_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    veri_ilerleme_api_settings_veri_ilerleme_get: {
        parameters: {
            query?: {
                anahtar?: string;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    veri_sifirlama_api_settings_veri_sifirlama_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    anahtar_cakisma_api_settings_anahtar_cakisma_get: {
        parameters: {
            query?: {
                sinir?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_backups_api_settings_backups_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_backup_api_settings_backups_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_backups_api_settings_backups_delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_backup_api_settings_backups__name__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                name: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    restore_backup_api_settings_backups__name__restore_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                name: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_comparisons_api_quotes_comparisons_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                search?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                page?: number;
                page_size?: number;
                status?: string | null;
                currency?: string | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Sütunlar: GET /api/tablolar/teklifler/sutunlar */
                tf?: string[] | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    savings_api_quotes_savings_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                currency?: string | null;
                product_id?: number | null;
                limit?: number;
                offset?: number;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Sütunlar: GET /api/tablolar/tasarruf/sutunlar */
                tf?: string[] | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun) */
                siralama?: string | null;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Tablo araması (Tur 65-A): virgüllü terimler, her terim satırın görünen bir sütununda (VE) — diğer listelerle aynı kural (app.services.arama) */
                search?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    donem_ozeti_api_quotes_donem_ozeti_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer */
                bas?: string | null;
                /** @description Dönem bitişi YYYY-AA-GG (dahil) */
                bit?: string | null;
                /** @description Harcamaya göre ilk N ürün */
                n?: number;
                /** @description Hizmet sayılacak ürün grubu kimlikleri (tekrarlanabilir; alt gruplar dahil). Yoksa malzeme/hizmet bölümü 'hizmet grupları seçilmedi' */
                hizmet?: number[] | null;
                /** @description İlk N sıralama ölçütü: harcama (varsayılan) | siparis | miktar (yalnız `birim`deki ürünler) | fiyat (yalnız `birim` + `para_birimi`ndeki ürünler) */
                sira?: string | null;
                /** @description miktar/fiyat sıralamasında ölçü birimi (yoksa kapsamda en sık) */
                birim?: string | null;
                /** @description fiyat sıralamasında para birimi (yoksa kapsamda en sık) */
                para_birimi?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_comparison_api_quotes_comparisons__key__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                key: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    quotes_summary_api_quotes_summary_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                top?: number;
                tasarruf?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_orders_api_export_orders_xlsx_get: {
        parameters: {
            query?: {
                company_id?: number | null;
                supplier_id?: number | null;
                order_type?: string | null;
                status?: string | null;
                year?: number | null;
                search?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                gecikmis?: boolean;
                faturasiz?: boolean;
                tek_kaynak?: boolean;
                /** @description Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı) */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları */
                sutunlar?: string | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_suppliers_api_export_suppliers_xlsx_get: {
        parameters: {
            query?: {
                search?: string | null;
                is_group_co?: boolean | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                sekme?: string | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı) */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları */
                sutunlar?: string | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_quotes_api_export_quotes_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                search?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                status?: string | null;
                currency?: string | null;
                keys?: string[] | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı) */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları */
                sutunlar?: string | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_order_items_api_export_order_items_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                supplier_id?: number | null;
                product_id?: number | null;
                currency?: string | null;
                search?: string | null;
                min_sapma?: number | null;
                yon?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                item_ids?: number[] | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı) */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları */
                sutunlar?: string | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_talepler_api_export_talepler_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                search?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı) */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları */
                sutunlar?: string | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_products_api_export_products_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                sekme?: string | null;
                search?: string | null;
                supplier_id?: number | null;
                currency?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                product_ids?: number[] | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı) */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları */
                sutunlar?: string | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (liste ucuyla aynı; yıl yerine) */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil) */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_savings_api_export_savings_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                currency?: string | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı) */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları */
                sutunlar?: string | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun) */
                siralama?: string | null;
                search?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_urun_teklifleri_api_export_products__product_id__teklifler_xlsx_get: {
        parameters: {
            query?: {
                company_id?: number | null;
                /** @description Teklif tarihi aralığı başlangıcı YYYY-AA-GG (dahil) */
                bas?: string | null;
                /** @description Teklif tarihi aralığı bitişi YYYY-AA-GG (dahil) */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                product_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_risk_api_export_risk_xlsx_get: {
        parameters: {
            query?: {
                /** @description Risk ekranının AÇIK sekmesi: tek, gecikmis, faturasiz, onay, gecikmis_kalem, yogunlasma, dovizli_taahhut, kilit_kisi, oynak_tek_kaynak (Kilitli sekmesinde tablo yok → 400) */
                sekme?: string;
                year?: number | null;
                company_id?: number | null;
                /** @description Gecikmiş açık kalem sekme süzgeci: tedarikçi */
                supplier_id?: number | null;
                /** @description Gecikmiş açık kalem sekme süzgeci: firma */
                firma_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_teklif_karsilastirma_api_export_teklif_karsilastirma__order_id__xlsx_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_uyum_api_export_uyum_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_performans_api_export_performans_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Karne kapsamı: ekrandaki '≥N kalem' seçimi (0 = Tümü) */
                min_kalem?: number;
                /** @description Ekran 'Önceki' sütununu gösteriyorsa (yıl seçili, aynı aylar) 1 */
                onceki?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_mali_isler_api_export_mali_isler_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_harcama_api_export_harcama_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Ekrandaki ABC eşikleri: 80/95 | 70/90 */
                esik?: string;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_fiyat_api_export_fiyat_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Anomaliler kartında AÇIK liste: suphe | anomali (kapalıysa boş) */
                liste?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_portfoy_api_export_portfoy_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_kesfet_api_export_kesfet_xlsx_get: {
        parameters: {
            query?: {
                /** @description Ekrandaki Boyut */
                dim?: string;
                /** @description Ekrandaki Ölçü */
                measure?: string;
                /** @description Ekrandaki İkinci boyut (yoksa boş) */
                dim2?: string | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_ozet_api_export_ozet_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_nakliye_api_export_nakliye_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_veri_kapsami_api_export_veri_kapsami_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_yonetici_api_export_yonetici_xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_yonetici_pazarlik_api_export_yonetici_pazarlik__supplier_id__xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_yonetici_kategori_api_export_yonetici_kategori__category_id__xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                category_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    category_tree_api_categories__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_category_api_categories__post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kategorisiz_api_categories_kategorisiz_get: {
        parameters: {
            query?: {
                sayfa?: number;
                boyut?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    suggest_api_categories_suggest_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    apply_api_categories_apply_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    assign_product_api_categories_products__product_id__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                product_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    assign_products_bulk_api_categories_products_put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    rename_category_api_categories__category_id__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                category_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_category_api_categories__category_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                category_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_capabilities_api_capabilities_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_katalog_api_capabilities_katalog_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_products_api_products__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                sekme?: string | null;
                search?: string | null;
                supplier_id?: number | null;
                currency?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                page?: number;
                page_size?: number;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Sütunlar: GET /api/tablolar/urunler/sutunlar */
                tf?: string[] | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    urun_fiyat_gecmisi_api_products__product_id__fiyat_gecmisi_get: {
        parameters: {
            query?: {
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                product_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    urun_teklifleri_api_products__product_id__teklifler_get: {
        parameters: {
            query?: {
                company_id?: number | null;
                /** @description Teklif tarihi aralığı başlangıcı YYYY-AA-GG (dahil); `bit` ile birlikte */
                bas?: string | null;
                /** @description Teklif tarihi aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                product_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    icgoru_kalem_api_icgoru_kalem__item_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                item_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    icgoru_siparis_api_icgoru_siparis__order_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                order_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    icgoru_urun_api_icgoru_urun__product_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                product_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    icgoru_tedarikci_api_icgoru_tedarikci__supplier_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    icgoru_firma_api_icgoru_firma__company_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                company_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    icgoru_kalem_fiyat_dagilimi_api_icgoru_kalem__item_id__fiyat_dagilimi_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                item_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    icgoru_firma_profili_api_icgoru_firma__company_id__profil_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                company_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_fields_api_filters_fields_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_values_api_filters_values_get: {
        parameters: {
            query: {
                /** @description alan adı ya da alan:<anahtar> */
                field: string;
                year?: number | null;
                company_id?: number | null;
                limit?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    filtered_count_api_filters_count_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Tur 46-A (Mesaj 34 karar 2): `adimlar` = çip sırasıyla kümülatif sayı (o çipe kadar kalan sipariş) */
                adim?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_views_api_views_get: {
        parameters: {
            query?: {
                screen?: string | null;
                /** @description Tur 46-A: listenin başına sistem görünümü "Benim verilerim" (kişi izni varsa; id 0, `system`). Geri uyum: varsayılan kapalı */
                sistem?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_view_api_views_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ViewCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_view_api_views__view_id__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                view_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ViewUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_view_api_views__view_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                view_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    analiz_fiyat_api_analiz_fiyat_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer (Tur 40 R2 — Ürünler fiyat kartları) */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    analiz_portfoy_api_analiz_portfoy_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    analiz_nakit_api_analiz_nakit_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    analiz_risk_turleri_api_analiz_risk_turleri_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    analiz_ozet_ek_api_analiz_ozet_ek_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    analiz_gecikmis_kalem_api_analiz_gecikmis_kalem_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                supplier_id?: number | null;
                firma_id?: number | null;
                limit?: number;
                offset?: number;
                tesis_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    analiz_firma_gostergeleri_api_analiz_firma_gostergeleri_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    katalog_api_raporlar_katalog_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    calistir_api_raporlar_calistir_get: {
        parameters: {
            query?: {
                /** @description Rapor tanımı (JSON) */
                tanim?: string | null;
                rapor_id?: number | null;
                tf?: string[];
                /** @description Sayfalı sonuç: atlanacak satır (0'dan); limit ile birlikte */
                offset?: number;
                /** @description Sayfalı sonuç: sayfa başına satır (1–500; ekran 50 / 100 / 500). Verilmezse tümü */
                limit?: number | null;
                /** @description Tur 63-F: rapordan çıkarılan satırları ayrı liste olarak da döndür (toplama girmez; not gizliyse yalnız sahip/yönetici) */
                cikarilanlar?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    excel_api_raporlar_excel_get: {
        parameters: {
            query?: {
                tanim?: string | null;
                rapor_id?: number | null;
                tf?: string[];
                /** @description tablo araması (ekrandaki): görünen sütunlarda, terim ayracı ; ve rakam arası olmayan , — her terim (VE) */
                ara?: string | null;
                /** @description aramanın baktığı görünen sütunlar (anahtar); yoksa tümü */
                ara_sutun?: string[];
                /** @description başlık sıralaması `<sütun>:<asc|desc>` — sayı sayısal, metin Türkçe harf sırası, boş en sonda */
                sirala?: string | null;
                /** @description ekranda görünen sütunlar `a,b,c` (anahtar); yoksa tümü. Sütun seçicide kaldırılan Excel'e yazılmaz */
                sutunlar?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_raporlar_api_raporlar_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_rapor_api_raporlar_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RaporCreate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_rapor_api_raporlar__rapor_id__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RaporUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_rapor_api_raporlar__rapor_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    hazir_excel_api_raporlar_hazir__hazir_id__xlsx_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Dönem özeti: ilk N ürün (1–50, varsayılan 8); diğer raporlar yok sayar */
                n?: string | null;
                /** @description Dönem özeti: hizmet sayılacak ürün grubu kimliği (tekrarlanabilir; alt grupları dahil) */
                hizmet?: string[];
                /** @description Teslim süresi: kırılım tedarikci | urun | kategori (varsayılan tedarikci); diğer raporlar yok sayar */
                kirilim?: string | null;
                /** @description Parçalı alım: pencere (gün, 1–365, varsayılan 7); diğer raporlar yok sayar */
                gun?: string | null;
                /** @description Parçalı alım: pencerede en az sipariş (2–50, varsayılan 2); diğer raporlar yok sayar */
                en_az?: string | null;
                /** @description Dönem özeti: İlk N sıralama ölçütü harcama | siparis | miktar | fiyat (varsayılan harcama); diğer raporlar yok sayar */
                sira?: string | null;
                /** @description Dönem özeti: miktar/fiyat sıralamasında ölçü birimi (yoksa kapsamda en sık) */
                birim?: string | null;
                /** @description Dönem özeti: fiyat sıralamasında para birimi (yoksa kapsamda en sık) */
                para_birimi?: string | null;
                /** @description tablo araması (ekrandaki): görünen sütunlarda, terim ayracı ; ve rakam arası olmayan , — her terim (VE) */
                ara?: string | null;
                /** @description aramanın baktığı görünen sütunlar (anahtar); yoksa tümü */
                ara_sutun?: string[];
                /** @description başlık sıralaması `<sütun>:<asc|desc>` — sayı sayısal, metin Türkçe harf sırası, boş en sonda */
                sirala?: string | null;
                /** @description ekranda görünen sütunlar `a,b,c` (anahtar); yoksa tümü. Sütun seçicide kaldırılan Excel'e yazılmaz */
                sutunlar?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                hazir_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    hazir_rapor_api_raporlar_hazir__hazir_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer */
                bas?: string | null;
                /** @description Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte */
                bit?: string | null;
                /** @description Dönem özeti: ilk N ürün (1–50, varsayılan 8); diğer raporlar yok sayar */
                n?: string | null;
                /** @description Dönem özeti: hizmet sayılacak ürün grubu kimliği (tekrarlanabilir; alt grupları dahil) */
                hizmet?: string[];
                /** @description Teslim süresi: kırılım tedarikci | urun | kategori (varsayılan tedarikci); diğer raporlar yok sayar */
                kirilim?: string | null;
                /** @description Parçalı alım: pencere (gün, 1–365, varsayılan 7); diğer raporlar yok sayar */
                gun?: string | null;
                /** @description Parçalı alım: pencerede en az sipariş (2–50, varsayılan 2); diğer raporlar yok sayar */
                en_az?: string | null;
                /** @description Dönem özeti: İlk N sıralama ölçütü harcama | siparis | miktar | fiyat (varsayılan harcama); diğer raporlar yok sayar */
                sira?: string | null;
                /** @description Dönem özeti: miktar/fiyat sıralamasında ölçü birimi (yoksa kapsamda en sık) */
                birim?: string | null;
                /** @description Dönem özeti: fiyat sıralamasında para birimi (yoksa kapsamda en sık) */
                para_birimi?: string | null;
                /** @description Sayfalı sonuç: atlanacak satır (0'dan); limit ile birlikte */
                offset?: number;
                /** @description Sayfalı sonuç: sayfa başına satır (1–500; ekran 50 / 100 / 500). Verilmezse tümü */
                limit?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                hazir_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    alicilar_api_raporlar_alicilar_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paylasim_api_raporlar__rapor_id__paylasim_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    paylasim_degistir_api_raporlar__rapor_id__paylasim_put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PaylasimBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    alici_gorunumu_api_raporlar_alici_gorunumu_get: {
        parameters: {
            query: {
                hedef_tur: string;
                hedef_id: number;
                rapor_id?: number | null;
                hazir_id?: string | null;
                year?: number | null;
                company_id?: number | null;
                tam?: boolean;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    zamanlamalar_api_raporlar_zamanlamalar_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    zamanlama_ekle_api_raporlar_zamanlamalar_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ZamanlamaBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    zamanlama_onizle_api_raporlar_zamanlamalar_onizle_get: {
        parameters: {
            query: {
                siklik: string;
                saat: string;
                kayan_donem: string;
                gun?: number | null;
                bas?: string | null;
                bit?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    zamanlama_degistir_api_raporlar_zamanlamalar__zamanlama_id__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                zamanlama_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ZamanlamaBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    zamanlama_sil_api_raporlar_zamanlamalar__zamanlama_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                zamanlama_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    gonderilenler_api_raporlar_gonderilenler_get: {
        parameters: {
            query?: {
                kullanici_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    gonderilen_goruntu_api_raporlar_gonderilenler_kayit__gelen_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                gelen_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    gelen_kutusu_api_raporlar_gelen_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    gelen_sayi_api_raporlar_gelen_sayi_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    gelen_kaydi_api_raporlar_gelen__gelen_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                gelen_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    gelen_okundu_api_raporlar_gelen__gelen_id__okundu_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                gelen_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    gelen_dosya_api_raporlar_gelen__gelen_id__dosya_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                gelen_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_onizleme_api_raporlar__rapor_id__haric_onizleme_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HaricBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_ekle_api_raporlar__rapor_id__haric_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HaricBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_geri_al_api_raporlar__rapor_id__haric__haric_id__geri_al_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
                haric_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_not_api_raporlar__rapor_id__haric_not_put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                rapor_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HaricNotBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    hazir_haric_onizleme_api_raporlar_hazir__hazir_id__haric_onizleme_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                hazir_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HazirHaricBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    hazir_haric_ekle_api_raporlar_hazir__hazir_id__haric_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                hazir_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HazirHaricBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    bulgular_api_bulgular__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    bulgu_kaniti_api_bulgular_kanit_get: {
        parameters: {
            query: {
                kural: string;
                year?: number | null;
                company_id?: number | null;
                sayfa?: number;
                sayfa_boyu?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    bulgu_gecmisi_api_bulgular_gecmis_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                kural?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    bulgular_exceli_api_bulgular_excel_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    bulgu_eylemi_api_bulgular_eylem_post: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EylemGovdesi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    karsilastir_urun_api_karsilastir_urun_get: {
        parameters: {
            query?: {
                id?: number[] | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    karsilastir_tedarikci_api_karsilastir_tedarikci_get: {
        parameters: {
            query?: {
                id?: number[] | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    karsilastir_kalem_api_karsilastir_kalem_get: {
        parameters: {
            query?: {
                id?: number[] | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    karsilastir_teklif_api_karsilastir_teklif_get: {
        parameters: {
            query?: {
                key?: string[] | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    karsilastir_tesis_api_karsilastir_tesis_get: {
        parameters: {
            query?: {
                tesis?: number[] | null;
                yil?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    karsilastir_tesis_xlsx_api_karsilastir_tesis_xlsx_get: {
        parameters: {
            query?: {
                tesis?: number[] | null;
                yil?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    toplu_analiz_api_secim_analiz_get: {
        parameters: {
            query?: {
                tur?: string | null;
                id?: number[] | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    listeleri_getir_api_listeler__get: {
        parameters: {
            query?: {
                tur?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    liste_olustur_api_listeler__post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ListeGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    liste_ac_api_listeler__liste_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                liste_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    liste_adlandir_api_listeler__liste_id__put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                liste_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ListeAdGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    liste_sil_api_listeler__liste_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                liste_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    liste_kayit_cikar_api_listeler__liste_id__cikar_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                liste_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KayitCikarGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ozet_api_veri_duzeltme_ozet_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    elle_gruplar_api_veri_duzeltme_elle_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    elle_grup_api_veri_duzeltme_elle_grup_get: {
        parameters: {
            query: {
                tablo: string;
                alan: string;
                sayfa?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    elle_karar_api_veri_duzeltme_elle_karar_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KararGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    geri_al_api_veri_duzeltme_geri_al_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GeriAlGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kayit_api_veri_duzeltme_kayit_get: {
        parameters: {
            query?: {
                limit?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    benzer_api_veri_duzeltme_benzer_get: {
        parameters: {
            query: {
                varlik: string;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    benzer_onizleme_api_veri_duzeltme_benzer_onizleme_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KumeGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    benzer_birlestir_api_veri_duzeltme_benzer_birlestir_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KumeGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    benzer_ayri_api_veri_duzeltme_benzer_ayri_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AyriGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    benzer_ayri_ac_api_veri_duzeltme_benzer_ayri__ayri_id__delete: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                ayri_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ekip_ozeti_api_ekip_ozet_get: {
        parameters: {
            query?: {
                rol?: "satinalmaci" | "talepci" | "onayci";
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EkipOzeti"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kisi_detayi_api_ekip_kisi__kisi_id__get: {
        parameters: {
            query?: {
                rol?: "satinalmaci" | "talepci" | "onayci";
                year?: number | null;
                company_id?: number | null;
                sayfa?: number;
                sayfa_boyu?: number;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                kisi_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KisiDetayi"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    onay_zinciri_api_ekip_onay_zinciri_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["OnayZinciri"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kisi_esleme_api_ekip_kisi_esleme_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KisiEslemeEkrani"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kisi_birlestir_api_ekip_kisi_esleme_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BirlestirGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BirlestirSonucu"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kisi_kodlari_api_ekip_kisi_esleme_kod_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KodGirdi"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KodSonucu"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    kisi_birlestirme_geri_al_api_ekip_kisi_esleme__grup_id__geri_al_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                grup_id: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EslemeGrubu"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ekip_ayari_api_ekip_ayar_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AyarYaniti"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ekip_ayari_yaz_api_ekip_ayar_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AyarYaniti"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yonetici_birlestirme_api_yonetici_birlestirme_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yonetici_kural_disi_api_yonetici_kural_disi_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yonetici_seri_onay_api_yonetici_seri_onay_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yonetici_pazarlik_api_yonetici_pazarlik__supplier_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                supplier_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yonetici_kategori_api_yonetici_kategori__category_id__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                category_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    yonetici_secenekler_api_yonetici_secenekler_get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    ara_api_ara_get: {
        parameters: {
            query?: {
                q?: string;
                tur?: string | null;
                limit?: number;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AraYaniti"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_talepler_api_talepler__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                search?: string | null;
                sort_by?: string | null;
                sort_dir?: string | null;
                page?: number;
                page_size?: number;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). Sütunlar: GET /api/tablolar/talepler/sutunlar */
                tf?: string[] | null;
                /** @description Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine) */
                siralama?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_talep_api_talepler__req_id__get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                req_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    sutunlar_api_tablolar__tablo__sutunlar_get: {
        parameters: {
            query?: {
                eylem?: string | null;
                kullanici?: string | null;
                basarili?: boolean | null;
                baslangic?: string | null;
                bitis?: string | null;
                sonuc?: ("basarili" | "basarisiz" | "tamamlanmadi") | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                tablo: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    degerler_api_tablolar__tablo__degerler_get: {
        parameters: {
            query: {
                sutun: string;
                ara?: string | null;
                tf?: string[] | null;
                year?: number | null;
                company_id?: number | null;
                currency?: string | null;
                eylem?: string | null;
                kullanici?: string | null;
                basarili?: boolean | null;
                baslangic?: string | null;
                bitis?: string | null;
                bas?: string | null;
                bit?: string | null;
                sonuc?: ("basarili" | "basarisiz" | "tamamlanmadi") | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                tablo: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    varsayilan_gorunum_api_tablolar__tablo__varsayilan_gorunum_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                tablo: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    profil_varsayilan_api_tablolar__tablo__profil_varsayilan_put: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path: {
                tablo: string;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProfilVarsayilan"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    acik_siparisler_ozeti_api_acik_siparisler__get: {
        parameters: {
            query?: {
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    acik_siparisler_kirilimi_api_acik_siparisler_kirilim_get: {
        parameters: {
            query?: {
                /** @description firma · tesis (kapı açıkken) · tedarikci · satinalmaci */
                kirilim?: string;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    acik_siparisler_listesi_api_acik_siparisler_liste_get: {
        parameters: {
            query?: {
                /** @description gelecek · gecikmis · fatura · baglanti */
                kuyruk?: string;
                /** @description fatura alt sekmesi: fiyat · miktar · faturasiz · fiyatsiz · gelmesi gereken alt sekmesi: yaklasan (varsayılan) · tumu · termin_yok */
                alt?: string | null;
                /** @description bağlanma kuralı a–f (boş = tümü) */
                kural?: string | null;
                grupla?: boolean;
                supplier_id?: number | null;
                year?: number | null;
                company_id?: number | null;
                limit?: number;
                offset?: number;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir; farklı sütun VE) — kalem kataloğu: GET /api/tablolar/kalemler/sutunlar; `kuyruk_` önekli anahtarlar kuyruğun hesap sütunları (Kalan, Kalan/Fark TL, Termine/Gecikme, Kural, Kanıt — acik_siparis.kuyruk_sutunlari). Liste, toplamlar, gruplar ve Excel'e uygulanır; kuyruk sayaçlarına değil */
                tf?: string[] | null;
                /** @description Tur 48-D: kuyruk sütununun (`kuyruk_` önekli) değer listesi — yanıta `degerler` eklenir (tablo filtresi penceresi; diğer tf'lerin süzdüğü TÜM kümeden). Kalem kataloğu sütunu için /api/tablolar/kalemler/degerler */
                deger_sutun?: string | null;
                deger_ara?: string | null;
                /** @description Tur 64-A: liste araması (görünen sütunlar) */
                search?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    acik_tablo_katalogu_api_acik_siparisler_tablo_sutunlar_get: {
        parameters: {
            query?: {
                /** @description gelecek · gecikmis · fatura · baglanti */
                kuyruk?: string;
                alt?: string | null;
                kural?: string | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    acik_tablo_degerleri_api_acik_siparisler_tablo_degerler_get: {
        parameters: {
            query: {
                sutun: string;
                ara?: string | null;
                /** @description gelecek · gecikmis · fatura · baglanti */
                kuyruk?: string;
                alt?: string | null;
                kural?: string | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir; farklı sütun VE) — kalem kataloğu: GET /api/tablolar/kalemler/sutunlar; `kuyruk_` önekli anahtarlar kuyruğun hesap sütunları (Kalan, Kalan/Fark TL, Termine/Gecikme, Kural, Kanıt — acik_siparis.kuyruk_sutunlari). Liste, toplamlar, gruplar ve Excel'e uygulanır; kuyruk sayaçlarına değil */
                tf?: string[] | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    acik_siparisler_excel_api_acik_siparisler_excel_get: {
        parameters: {
            query?: {
                kuyruk?: string;
                alt?: string | null;
                kural?: string | null;
                grupla?: boolean;
                /** @description grup başlığındaki 'Excel · bu tedarikçi' */
                supplier_id?: number | null;
                year?: number | null;
                company_id?: number | null;
                /** @description Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir; farklı sütun VE) — kalem kataloğu: GET /api/tablolar/kalemler/sutunlar; `kuyruk_` önekli anahtarlar kuyruğun hesap sütunları (Kalan, Kalan/Fark TL, Termine/Gecikme, Kural, Kanıt — acik_siparis.kuyruk_sutunlari). Liste, toplamlar, gruplar ve Excel'e uygulanır; kuyruk sayaçlarına değil */
                tf?: string[] | null;
                /** @description Görünen sütunlar `a,b,c` (kalem kataloğu + `kuyruk_` anahtarları, ekran sırası); verilmezse kuyruğun varsayılan sütunları */
                sutunlar?: string | null;
                /** @description Tur 64-A: liste aramasıyla aynı süzme */
                search?: string | null;
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
                /** @description Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları. */
                secim?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_kurallar_api_ayarlar_kurallar_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_bekleyen_api_ayarlar_bekleyen_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_kurallari_api_ayarlar_haric_tutma_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_kurali_ekle_api_ayarlar_haric_tutma_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KuralBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_kurali_onizleme_api_ayarlar_haric_tutma_onizleme_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["KuralOnizlemeBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_kurali_etki_api_ayarlar_haric_tutma__kural_id__etki_get: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                kural_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    haric_kurali_geri_al_api_ayarlar_haric_tutma__kural_id__geri_al_post: {
        parameters: {
            query?: {
                /** @description Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, gecen_yil). Alan listesi: GET /api/filters/fields */
                f?: string[] | null;
            };
            header?: never;
            path: {
                kural_id: number;
            };
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    surum_ucu_api_surum_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: {
                session_token?: string;
            };
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SurumYaniti"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
