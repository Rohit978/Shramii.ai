SELECT r.service_day, t.name AS technician, s.slot, c.name AS customer,
       v.id, v.status, v.reason, c.opt_out
FROM schedule s
JOIN runs r ON r.id = s.run_id
JOIN technicians t ON (t.run_id,t.id) = (s.run_id,s.tech)
JOIN visits v ON (v.run_id,v.id) = (s.run_id,s.visit)
JOIN customers c ON (c.run_id,c.id) = (v.run_id,v.id)
WHERE s.run_id = %s
ORDER BY t.id, s.slot;
