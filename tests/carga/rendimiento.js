// Prueba de rendimiento: 20 meseros simultáneos durante 2 minutos con la carga normal de un turno.
// Cada mesero consulta mesas y menú, envía una comanda y la revisa, con 1 a 3 s entre acciones.
import { sleep } from 'k6';
import { preparar, comandar, leer } from './comun.js';

export const options = {
  scenarios: {
    meseros: { executor: 'constant-vus', vus: 20, duration: '2m' },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{name:GET tables}': ['p(95)<800'],
    'http_req_duration{name:GET menu}': ['p(95)<800'],
    'http_req_duration{name:POST orders}': ['p(95)<1500'],
    checks: ['rate>0.99'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  return preparar();
}

export default function (d) {
  leer(d, 'tables', 'GET tables');
  sleep(1 + Math.random() * 2);
  leer(d, 'menu', 'GET menu');
  sleep(1 + Math.random() * 2);
  const o = comandar(d);
  if (o.status === 201) {
    leer(d, `orders/${o.json('data.id')}`, 'GET order');
  }
  sleep(1 + Math.random() * 2);
}

export function handleSummary(data) {
  return { 'resultados/rendimiento.json': JSON.stringify(data, null, 2), stdout: textSummary(data) };
}

function textSummary(data) {
  const m = data.metrics;
  const line = (n) => {
    const v = m[n] && m[n].values;
    return v ? `${n.padEnd(42)} avg=${v.avg.toFixed(1)}ms p95=${v['p(95)'].toFixed(1)}ms max=${v.max.toFixed(1)}ms` : `${n}: sin datos`;
  };
  return [
    `peticiones: ${m.http_reqs.values.count}  tasa: ${m.http_reqs.values.rate.toFixed(2)} req/s`,
    `errores: ${(m.http_req_failed.values.rate * 100).toFixed(2)} %`,
    line('http_req_duration'),
    line('http_req_duration{name:GET tables}'),
    line('http_req_duration{name:GET menu}'),
    line('http_req_duration{name:POST orders}'),
    line('http_req_duration{name:GET order}'),
    '',
  ].join('\n');
}
