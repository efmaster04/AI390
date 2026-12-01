# external_raw fetch notes (2026-12-01)

Reproduce: `python3 scripts/fetch_external.py [mevzuat|ibb|iski|all]` (stdlib + requests, UA `corpus-fetch/1.0`, 1 req / 2 s / site, cache = existing files not re-downloaded).

Sources and access
- mevzuat.gov.tr: robots.txt only has Googlebot noindex lines. List via DataTables POST `/Anasayfa/MevzuatDatatable` (forms kanunlar / yonetmelikler (TumYonetmelik) / tebligler; antiforgery token taken from the home page form; AranacakYer=2 title search). Text from `/anasayfa/MevzuatFihristDetayIframe?MevzuatTur=..&MevzuatNo=..&MevzuatTertip=..`.
  Queries: core laws by MevzuatNo (14), 16 core regulation titles, ~46 topic terms (Belediye, Büyükşehir, Su ve Kanalizasyon, Zabıta, Atık, İmar, Ruhsat, ...) over 3 forms -> 1313 raw candidates, filtered by title regex (TITLE_OK / TITLE_BAD in script) and ordered core -> municipal-name -> rest.
- ibb.istanbul: robots allows all except /_nuxt. Pages are server-rendered; PDFs live on uploads.ibb.istanbul (linked from the pages, host has no robots.txt). Lists: yonetmelikler, kamu-hizmet-standartlari, kamu-hizmet-envanteri, ucret-tarifeleri 2023-2026.
- iski.istanbul: Nuxt SPA, no robots.txt (SPA fallback). Content read from its public CMS API iskiapi.iski.istanbul/api (sayfalar/iski-mevzuati download links, hizmetler pages); PDFs/DOC via iskiapi.iski.istanbul/uploads.

Status: run stopped at the ~75 minute limit, NOT exhausted.
- mevzuat: ~74 docs saved, order was core first, then municipal-name titles; remaining candidates not fetched (4982, 6306 not reached; rerun continues from cache).
- ibb: only first list pages processed (yonetmelik + part of KHS). Most KHS PDFs rejected for e-mail addresses; ücret tarifeleri 2023-2026 lists were NOT processed yet (largest remaining source).
- iski: all 15+ regulation files in iski-mevzuati done; citizen guide pages mostly < 300 words.
Notes: iski "Genel Kurul Kararları" PDFs were removed (council decisions). `source_page` for iski hizmetler URLs is the SPA route, content came from the API URL in `source_api`.
