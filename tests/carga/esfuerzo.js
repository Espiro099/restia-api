// Prueba de esfuerzo en tres fases:
//  1. pico: 1,000 peticiones concurrentes (1,000 VUs, una petición cada uno) en menos de 5 s.
//  2. escalera: la tasa sube de 25 a 800 req/s para encontrar el punto de ruptura.
//  3. recuperacion: 10 req/s durante 40 s para ver si el servidor vuelve a la normalidad.
import { textSummary } from 'https://jslib.k6.io/k6-summary/0.1.0/index.js';
import { preparar, leer } from './comun.js';

export const options = {
  setupTimeout: '60s',
  scenarios: {
    pico: {
      executor: 'per-vu-iterations', vus: 1000, iterations: 1, maxDuration: '30s',
      exec: 'pico', tags: { fase: 'pico' },
    },
    escalera: {
      executor: 'ramping-arrival-rate', startTime: '35s', exec: 'escalera', tags: { fase: 'escalera' },
      startRate: 25, timeUnit: '1s', preAllocatedVUs: 400, maxVUs: 1500,
      stages: [
        { target: 25, duration: '15s' },
        { target: 50, duration: '15s' },
        { target: 100, duration: '15s' },
        { target: 200, duration: '15s' },
        { target: 400, duration: '15s' },
        { target: 800, duration: '15s' },
      ],
    },
    recuperacion: {
      executor: 'constant-arrival-rate', startTime: '135s', exec: 'escalera', tags: { fase: 'recuperacion' },
      rate: 10, timeUnit: '1s', duration: '40s', preAllocatedVUs: 20,
    },
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  // Sin umbrales que detengan la prueba: se busca el punto de ruptura, no aprobar.
  thresholds: {
    'http_req_failed{fase:pico}': ['rate>=0'],
    'http_req_failed{fase:escalera}': ['rate>=0'],
    'http_req_failed{fase:recuperacion}': ['rate>=0'],
    'http_req_duration{fase:pico}': ['max>=0'],
    'http_req_duration{fase:escalera}': ['max>=0'],
    'http_req_duration{fase:recuperacion}': ['max>=0'],
  },
};

export function setup() {
  return preparar();
}

export function pico(d) {
  leer(d, 'tables', 'GET tables');
}

export function escalera(d) {
  leer(d, 'tables', 'GET tables');
}

export function handleSummary(data) {
  return { 'resultados/esfuerzo.json': JSON.stringify(data, null, 2), stdout: textSummary(data, { indent: ' ', enableColors: false }) };
}
