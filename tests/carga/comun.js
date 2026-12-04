// Utilidades compartidas por las pruebas de carga (k6). La app Android hace el mismo recorrido:
// alta del dispositivo con un código, login y llamadas con el access token.
import http from 'k6/http';
import { check, fail } from 'k6';
import { uuidv4 } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js';

export const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8080/api/v1';
const JSON_HEADERS = { 'Content-Type': 'application/json', Accept: 'application/json' };

export function headers(token, extra = {}) {
  return { headers: Object.assign({}, JSON_HEADERS, { Authorization: `Bearer ${token}` }, extra) };
}

/** Registra un dispositivo, inicia sesión y abre una mesa libre. Se ejecuta una vez (setup). */
export function preparar() {
  const deviceUuid = uuidv4();
  const alta = http.post(`${BASE}/auth/mobile/enroll`, JSON.stringify({
    code: __ENV.ENROLL_CODE, deviceUuid, displayName: 'k6',
  }), { headers: JSON_HEADERS });
  if (alta.status !== 201) fail(`alta ${alta.status} ${alta.body}`);
  const dev = alta.json('data');
  const login = http.post(`${BASE}/auth/mobile/login`, JSON.stringify({
    email: __ENV.EMAIL, password: __ENV.PASSWORD, deviceUuid, deviceCredential: dev.deviceCredential,
  }), { headers: JSON_HEADERS });
  if (login.status !== 201) fail(`login ${login.status}`);
  const token = login.json('data.accessToken');
  const branch = dev.device.branchId;

  const mesas = http.get(`${BASE}/branches/${branch}/tables`, headers(token)).json('data');
  const libre = mesas.find((m) => m.operationalState === 'LIBRE');
  const sesion = http.post(`${BASE}/branches/${branch}/table-sessions`,
    JSON.stringify({ tableIds: [libre.id], guestCount: 4 }), headers(token, { 'Idempotency-Key': uuidv4() }));
  if (sesion.status !== 201) fail(`abrir mesa ${sesion.status} ${sesion.body}`);
  const menu = http.get(`${BASE}/branches/${branch}/menu`, headers(token)).json('data.products');
  const sopa = menu.find((p) => p.code === 'SOPA');
  return { token, branch, sessionId: sesion.json('data.id'), productId: sopa.id };
}

export function comandar(d, tags) {
  const r = http.post(`${BASE}/branches/${d.branch}/orders`, JSON.stringify({
    sessionId: d.sessionId, clientOrderUuid: uuidv4(), items: [{ productId: d.productId, quantity: 1 }],
  }), Object.assign(headers(d.token, { 'Idempotency-Key': uuidv4() }), { tags: Object.assign({ name: 'POST orders' }, tags) }));
  check(r, { 'comanda 201': (x) => x.status === 201 });
  return r;
}

export function leer(d, path, name, tags) {
  const r = http.get(`${BASE}/branches/${d.branch}/${path}`, Object.assign(headers(d.token), { tags: Object.assign({ name }, tags) }));
  check(r, { [`${name} 200`]: (x) => x.status === 200 });
  return r;
}

export { uuidv4 };
