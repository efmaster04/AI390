-- Synthetic Yeşilvadi sandbox fixtures.
INSERT INTO departments (id, code, name_tr, name_en, sla_hours, email) VALUES
    (1, 'public_works', 'Fen İşleri ve Ulaşım Müdürlüğü', 'Public Works and Transportation Directorate', 72, NULL),
    (2, 'sanitation', 'Temizlik İşleri Müdürlüğü', 'Sanitation Directorate', 72, NULL),
    (3, 'water_sewer', 'Su ve Kanalizasyon Müdürlüğü', 'Water and Sewerage Directorate', 24, NULL),
    (4, 'parks_green', 'Park ve Bahçeler Müdürlüğü', 'Parks and Gardens Directorate', 72, NULL),
    (5, 'veterinary_services', 'Veteriner İşleri Müdürlüğü', 'Veterinary Services Directorate', 24, NULL),
    (6, 'environmental_protection', 'Zabıta Müdürlüğü', 'Environmental Protection Directorate', 72, NULL);

INSERT INTO neighborhoods (id, name, district_zone) VALUES
    (1, 'Merkez', 'central'),
    (2, 'Yeşilova', 'south'),
    (3, 'Kavaklı', 'west'),
    (4, 'Gölbaşı', 'east'),
    (5, 'Ihlamur', 'north'),
    (6, 'Pınartepe', 'west'),
    (7, 'Çınarlık', 'north'),
    (8, 'Bahçelievler', 'south');

INSERT INTO collection_schedule (neighborhood_id, waste_type, weekday, time_window) VALUES
    (1, 'general', 'Monday', '07:00–10:00'),
    (2, 'general', 'Tuesday', '07:00–10:00'),
    (3, 'general', 'Wednesday', '07:00–10:00'),
    (4, 'general', 'Thursday', '08:00–11:00'),
    (5, 'general', 'Friday', '08:00–11:00'),
    (6, 'general', 'Saturday', '09:00–12:00'),
    (7, 'general', 'Monday', '08:00–11:00'),
    (8, 'general', 'Tuesday', '08:00–11:00'),
    (1, 'recycling', 'Thursday', '10:00–12:00'),
    (7, 'recycling', 'Friday', '10:00–12:00');

INSERT INTO facilities (type, name, neighborhood_id, opening_hours, address) VALUES
    ('library', 'Merkez Kütüphanesi', 1, 'Monday–Saturday 09:00–18:00', 'Yaprak Sokak No 2'),
    ('park', 'Yeşilova Parkı', 2, 'Daily 08:00–20:00', 'Söğüt Sokak No 8'),
    ('social_center', 'Kavaklı Kültür Merkezi', 3, 'Monday–Saturday 09:00–17:00', 'Serçe Sokak No 5'),
    ('recycling_point', 'Gölbaşı Geri Dönüşüm Noktası', 4, 'Monday–Friday 08:00–16:00', 'Sazlık Sokak No 12'),
    ('health_clinic', 'Ihlamur Sağlık Noktası', 5, 'Monday–Friday 09:00–17:00', 'Tomurcuk Sokak No 3'),
    ('library', 'Pınartepe Kütüphanesi', 6, 'Tuesday–Saturday 10:00–18:00', 'Ayaz Sokak No 4'),
    ('park', 'Çınarlık Parkı', 7, 'Daily 08:00–21:00', 'Çınar Sokak No 1'),
    ('social_center', 'Bahçelievler Sosyal Merkezi', 8, 'Monday–Saturday 10:00–19:00', 'Fidan Sokak No 6');

-- The corpus guides do not publish tariff amounts for these services.
INSERT INTO fees_2026 (item_code, service, service_tr, amount_try, valid_from) VALUES
    ('SBX-MARRIAGE', 'Marriage application', 'Nikâh başvurusu', 650, '2026-01-01'),
    ('SBX-BUILDING', 'Building permit file', 'Yapı ruhsatı dosyası', 900, '2026-01-01'),
    ('SBX-WATER', 'Water subscription', 'Su aboneliği', 450, '2026-01-01'),
    ('SBX-PET', 'Pet registration', 'Evcil hayvan kaydı', 150, '2026-01-01'),
    ('SBX-STALL', 'Temporary stand application', 'Geçici stant başvurusu', 300, '2026-01-01'),
    ('SBX-BULKY', 'Bulky waste collection', 'Hacimli atık toplama', 200, '2026-01-01'),
    ('SBX-CARD', 'Library card replacement', 'Kütüphane kartı yenileme', 30, '2026-01-01'),
    ('SBX-RECEIPT', 'Payment receipt copy', 'Ödeme belgesi sureti', 20, '2026-01-01');

INSERT INTO tickets (ticket_id, created_at, updated_at, channel, language, category,
    department_id, neighborhood_id, street, description, urgency, urgency_reason,
    status, contact_last4, citizen_ref, staff_note, resolved_at) VALUES
    ('YV-2026-000001', '2026-11-30T08:00:00Z', '2026-11-30T08:00:00Z', 'web', 'tr',
     'roads_sidewalks', 1, 7, 'Çınar Sokak', 'Yaya yolundaki rögar kapağı açık.', 'P1',
     'An open manhole exposes pedestrians to immediate harm.', 'open', '4821', 'fixture-a', 'Synthetic review note', NULL),
    ('YV-2026-000002', '2026-11-30T12:00:00Z', '2026-11-30T13:00:00Z', 'phone', 'tr',
     'roads_sidewalks', 1, 7, 'Çınar Sokak', 'Sokaktaki açık rögar yayalar için tehlikeli.', 'P1',
     'Pedestrians are exposed to an open manhole.', 'in_progress', '6814', NULL, NULL, NULL),
    ('YV-2026-000003', '2026-11-27T10:00:00Z', '2026-11-28T12:00:00Z', 'web', 'en',
     'street_lighting', 1, 1, 'Yaprak Sokak', 'One lamp beside the library has failed.', 'P3',
     'Single failed streetlight.', 'resolved', '2274', NULL, NULL, '2026-11-28T12:00:00Z'),
    ('YV-2026-000004', '2026-11-29T15:00:00Z', '2026-11-29T15:00:00Z', 'web', 'tr',
     'waste_collection', 2, 2, 'Söğüt Sokak', 'Evsel atık konteyneri boşaltılmadı.', 'P3',
     'Routine missed household collection.', 'open', '7346', NULL, NULL, NULL),
    ('YV-2026-000005', '2026-11-30T07:00:00Z', '2026-11-30T09:00:00Z', 'phone', 'tr',
     'water_sewer', 3, 3, 'Serçe Sokak', 'Taşan kanalizasyon sokakta birikti.', 'P2',
     'Sewage is overflowing onto the street.', 'in_progress', '9032', NULL, NULL, NULL),
    ('YV-2026-000006', '2026-11-25T11:00:00Z', '2026-11-26T09:00:00Z', 'web', 'en',
     'parks_green', 4, 4, 'Sazlık Sokak', 'The park bench paint is peeling and the bench remains usable.', 'P4',
     'Cosmetic damage only.', 'resolved', '4455', NULL, NULL, '2026-11-26T09:00:00Z'),
    ('YV-2026-000007', '2026-11-30T14:00:00Z', '2026-11-30T14:00:00Z', 'web', 'tr',
     'traffic_signals', 1, 5, 'Tomurcuk Sokak', 'Kavşakta iki yöne aynı anda yeşil yanıyor.', 'P1',
     'Conflicting signals expose traffic to an immediate collision hazard.', 'open', '3108', NULL, NULL, NULL),
    ('YV-2026-000008', '2026-11-27T13:00:00Z', '2026-11-27T16:00:00Z', 'walk-in', 'tr',
     'animals', 5, 6, 'Ayaz Sokak', 'Parkta yürümekte zorlanan bir sokak kedisi var.', 'P3',
     'Routine veterinary assessment requested.', 'resolved', '5942', NULL, NULL, '2026-11-27T16:00:00Z'),
    ('YV-2026-000009', '2026-11-30T18:00:00Z', '2026-11-30T18:00:00Z', 'web', 'en',
     'noise_environment', 6, 8, 'Fidan Sokak', 'Construction noise continues into the evening.', 'P3',
     'Noise complaint without an immediate safety hazard.', 'open', '7765', NULL, NULL, NULL),
    ('YV-2026-000010', '2026-11-28T08:00:00Z', '2026-11-28T14:00:00Z', 'web', 'tr',
     'roads_sidewalks', 1, 7, 'Çınar Sokak', 'Kaldırım taşı yerinden oynamış.', 'P3',
     'Routine pavement maintenance.', 'open', '1553', NULL, NULL, NULL),
    ('YV-2026-000011', '2026-11-26T10:00:00Z', '2026-11-27T10:00:00Z', 'web', 'en',
     'waste_collection', 2, 1, 'Yaprak Sokak', 'A container was reported missing from the pavement.', 'P3',
     'Routine container issue.', 'rejected', '0739', NULL, 'Synthetic fixture rejected after review', NULL),
    ('YV-2026-000012', '2026-11-28T12:00:00Z', '2026-11-28T12:00:00Z', 'web', 'tr',
     'parks_green', 4, 2, 'Söğüt Sokak', 'Park tabelasının boyasında renk solması var.', 'P4',
     'Cosmetic wear on a readable sign.', 'open', '2417', NULL, NULL, NULL);
