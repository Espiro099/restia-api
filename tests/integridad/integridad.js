// Revisión de integridad directa en MongoDB (caja gris). Se ejecuta con mongosh después de Newman y de
// las pruebas de carga: ninguna referencia debe apuntar a un documento que no existe, cada partida debe
// tener tantas unidades como su cantidad y una mesa no puede estar en dos sesiones activas.
//   mongosh --quiet "mongodb://127.0.0.1:27018/restia?replicaSet=rs-restia" tests/integridad/integridad.js
const refs = [
  ['orders', 'session_id', 'table_sessions'],
  ['orders', 'branch_id', 'branches'],
  ['order_items', 'order_id', 'orders'],
  ['order_items', 'product_id', 'products'],
  ['order_item_units', 'order_item_id', 'order_items'],
  ['order_item_units', 'order_id', 'orders'],
  ['table_assignments', 'table_id', 'tables'],
  ['table_assignments', 'session_id', 'table_sessions'],
  ['table_sessions', 'branch_id', 'branches'],
  ['tables', 'branch_id', 'branches'],
  ['devices', 'branch_id', 'branches'],
  ['auth_sessions', 'user_id', 'users'],
  ['personal_access_tokens', 'auth_session_id', 'auth_sessions'],
  ['user_branch_memberships', 'user_id', 'users'],
  ['user_branch_memberships', 'branch_id', 'branches'],
];

let fallas = 0;
const filas = [];
for (const [hijo, campo, padre] of refs) {
  const total = db.getCollection(hijo).countDocuments({ [campo]: { $ne: null } });
  const huerfanos = db.getCollection(hijo).aggregate([
    { $match: { [campo]: { $ne: null } } },
    { $lookup: { from: padre, localField: campo, foreignField: '_id', as: 'p' } },
    { $match: { p: { $size: 0 } } },
    { $count: 'n' },
  ]).toArray();
  const n = huerfanos.length ? huerfanos[0].n : 0;
  fallas += n;
  filas.push({ regla: `${hijo}.${campo} -> ${padre}`, revisados: total, huerfanos: n });
}

// Cada partida tiene exactamente `quantity` unidades.
const desiguales = db.order_items.aggregate([
  { $lookup: { from: 'order_item_units', localField: '_id', foreignField: 'order_item_id', as: 'u' } },
  { $project: { quantity: 1, n: { $size: '$u' } } },
  { $match: { $expr: { $ne: ['$quantity', '$n'] } } },
  { $count: 'n' },
]).toArray();
const nd = desiguales.length ? desiguales[0].n : 0;
fallas += nd;
filas.push({ regla: 'order_items.quantity = unidades', revisados: db.order_items.countDocuments(), huerfanos: nd });

// Una mesa no puede tener dos asignaciones activas.
const dobles = db.table_assignments.aggregate([
  { $match: { active: true } },
  { $group: { _id: '$table_id', n: { $sum: 1 } } },
  { $match: { n: { $gt: 1 } } },
  { $count: 'n' },
]).toArray();
const nm = dobles.length ? dobles[0].n : 0;
fallas += nm;
filas.push({ regla: 'mesa con una sola sesión activa', revisados: db.table_assignments.countDocuments({ active: true }), huerfanos: nm });

// clientOrderUuid es único: el reenvío de la app no duplica comandas.
const repetidas = db.orders.aggregate([
  { $group: { _id: '$client_order_uuid', n: { $sum: 1 } } },
  { $match: { _id: { $ne: null }, n: { $gt: 1 } } },
  { $count: 'n' },
]).toArray();
const nr = repetidas.length ? repetidas[0].n : 0;
fallas += nr;
filas.push({ regla: 'comandas sin duplicar (client_order_uuid)', revisados: db.orders.countDocuments(), huerfanos: nr });

print('| Regla | Documentos revisados | Violaciones |');
print('|---|---|---|');
filas.forEach((f) => print(`| ${f.regla} | ${f.revisados} | ${f.huerfanos} |`));
print(`\nTotal de violaciones: ${fallas}`);
if (fallas > 0) quit(1);
