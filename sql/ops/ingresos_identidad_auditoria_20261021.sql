BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '10s';
SELECT json_build_object('kind','audit_runtime','queried_at',now(),'read_only',current_setting('transaction_read_only'));
SELECT json_build_object('kind','audit_schema','columns',json_agg(json_build_object('name',column_name,'type',data_type)))
FROM information_schema.columns WHERE table_schema='public' AND table_name='audit_log';
SELECT json_build_object('kind','audit_range','first',min(ts),'last',max(ts)) FROM audit_log;
SELECT json_build_object('kind','audit','rows',COALESCE(json_agg(x ORDER BY x.ts,x.id),'[]'::json)) FROM (
 SELECT a.id,a.ts,a.user_id,u.nombre AS usuario,a.role,a.method,a.path,a.status_code,
        jsonb_typeof(to_jsonb(a)->'body') AS body_type,
        to_jsonb(a)->'body'->'equipo' AS equipo,
        CASE WHEN jsonb_typeof(to_jsonb(a)->'body'->'items')='array'
             THEN (SELECT jsonb_agg(item->'equipo') FROM jsonb_array_elements(to_jsonb(a)->'body'->'items') item)
             ELSE NULL END AS equipos,
        to_jsonb(a)->'body'->'target_id' AS target_id,
        to_jsonb(a)->'body'->'source_id' AS source_id,
        to_jsonb(a)->'body'->'numero_serie' AS numero_serie,
        to_jsonb(a)->'body'->'numero_interno' AS numero_interno,
        to_jsonb(a)->'body'->'tipo_equipo' AS tipo_equipo
 FROM audit_log a LEFT JOIN users u ON u.id=a.user_id
 WHERE a.ts >= '2026-04-01' AND (
   (a.path LIKE '/api/ingresos/%' AND (a.body::text LIKE '%M15B11090004%' OR a.body::text LIKE '%3358%'))
   OR a.path IN ('/api/devices/17095/identificadores/','/api/devices/29368/identificadores/')
   OR (a.path = '/api/devices/merge/' AND (a.body::text LIKE '%17095%' OR a.body::text LIKE '%29368%'))
 ) ORDER BY a.ts,a.id LIMIT 100
) x;
SELECT json_build_object('kind','ingreso_events','rows',COALESCE(json_agg(x ORDER BY x.ts,x.id),'[]'::json)) FROM (
 SELECT e.id,e.ingreso_id,e.ticket_id,e.usuario_id,u.nombre AS usuario,e.ts,e.de_estado,e.a_estado,e.comentario
 FROM ingreso_events e LEFT JOIN users u ON u.id=e.usuario_id
 WHERE e.ingreso_id IN (17095,29174,29872) OR e.ticket_id IN (17095,29174,29872)
 ORDER BY e.ts,e.id LIMIT 100
) x;
ROLLBACK;
