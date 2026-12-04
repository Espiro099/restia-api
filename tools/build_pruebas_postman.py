"""Genera las colecciones de Postman de caja gris (Act. 4.1) en postman/pruebas.

Recorren el flujo de la app Android contra la API real: alta del dispositivo, login, mesas, menú,
abrir mesa y comandar; después datos malformados, validaciones del frontend saltadas y tokens no
válidos. Se ejecutan con Newman en .github/workflows/pruebas.yml.

    python tools/build_pruebas_postman.py
"""
import json
import os

OUT = os.path.join(os.path.dirname(__file__), '..', 'postman', 'pruebas')
AUTH = {'type': 'bearer', 'bearer': [{'key': 'token', 'value': '{{accessToken}}', 'type': 'string'}]}
NOAUTH = {'type': 'noauth'}


def req(name, method, path, body=None, tests='', pre='', auth=None, headers=None, raw=None):
    h = [{'key': 'Accept', 'value': 'application/json'}]
    if body is not None or raw is not None:
        h.append({'key': 'Content-Type', 'value': 'application/json'})
    for k, v in (headers or {}).items():
        h.append({'key': k, 'value': v})
    item = {
        'name': name,
        'request': {
            'method': method,
            'header': h,
            'url': {'raw': '{{baseUrl}}' + path, 'host': ['{{baseUrl}}'], 'path': [p for p in path.split('/') if p]},
            'auth': auth if auth is not None else AUTH,
        },
        'event': [],
    }
    if raw is not None:
        item['request']['body'] = {'mode': 'raw', 'raw': raw}
    elif body is not None:
        item['request']['body'] = {'mode': 'raw', 'raw': json.dumps(body, ensure_ascii=False, indent=2)}
    if pre:
        item['event'].append({'listen': 'prerequest', 'script': {'type': 'text/javascript', 'exec': pre.strip().split('\n')}})
    if tests:
        item['event'].append({'listen': 'test', 'script': {'type': 'text/javascript', 'exec': tests.strip().split('\n')}})
    return item


def error(status, code=None):
    """Prueba de un error del contrato: estado, cuerpo {error: {code, message, requestId}} y sin traza."""
    s = f"""
pm.test('responde {status}', () => pm.response.to.have.status({status}));
pm.test('error con el formato del contrato', () => {{
  const e = pm.response.json().error;
  pm.expect(e).to.be.an('object');
  pm.expect(e.code).to.be.a('string');
  pm.expect(e.message).to.be.a('string');
  pm.expect(e.requestId).to.be.a('string');
  pm.expect(JSON.stringify(pm.response.json())).to.not.match(/Stack trace|vendor\\/laravel|Exception in/);
}});
"""
    if code:
        s += f"pm.test('código {code}', () => pm.expect(pm.response.json().error.code).to.eql('{code}'));\n"
    s += "pm.test('responde en menos de 2 s', () => pm.expect(pm.response.responseTime).to.be.below(2000));\n"
    return s


B = '/branches/{{branchId}}'
ORDER = lambda items, client='{{$guid}}': {'sessionId': '{{tableSessionId}}', 'clientOrderUuid': client, 'items': items}
SOPA = [{'productId': '{{sopaId}}', 'quantity': 2, 'notes': 'Sin cebolla'}]
KEY = {'Idempotency-Key': '{{$guid}}'}

feliz = [
    req('Registra el dispositivo con el código de alta', 'POST', '/auth/mobile/enroll',
        {'code': '{{enrollCode}}', 'deviceUuid': '{{deviceUuid}}', 'displayName': 'Tableta de pruebas'},
        pre="pm.collectionVariables.set('deviceUuid', require('uuid').v4());",
        auth=NOAUTH, tests="""
pm.test('201 Created', () => pm.response.to.have.status(201));
const d = pm.response.json().data;
pm.test('devuelve el dispositivo ACTIVE y su credencial', () => {
  pm.expect(d.device.status).to.eql('ACTIVE');
  pm.expect(d.deviceCredential.length).to.be.at.least(32);
});
pm.test('no se guarda en caché', () => pm.expect(pm.response.headers.get('Cache-Control')).to.include('no-store'));
pm.collectionVariables.set('deviceCredential', d.deviceCredential);
pm.collectionVariables.set('branchId', d.device.branchId);
"""),
    req('Inicia sesión como mesero en el dispositivo', 'POST', '/auth/mobile/login',
        {'email': '{{email}}', 'password': '{{password}}', 'deviceUuid': '{{deviceUuid}}', 'deviceCredential': '{{deviceCredential}}'},
        auth=NOAUTH, tests="""
pm.test('201 Created', () => pm.response.to.have.status(201));
const d = pm.response.json().data;
pm.test('emite access token y refresh token', () => {
  pm.expect(d.accessToken).to.match(/^[0-9a-f]{24}\\|/);
  pm.expect(d.refreshToken.length).to.be.at.least(32);
  pm.expect(d.accessTokenExpiresIn).to.eql(900);
});
pm.collectionVariables.set('accessToken', d.accessToken);
pm.collectionVariables.set('refreshToken', d.refreshToken);
"""),
    req('Lista las mesas de la sucursal', 'GET', B + '/tables', tests="""
pm.test('200 OK', () => pm.response.to.have.status(200));
const mesas = pm.response.json().data;
pm.test('hay mesas con estado operativo', () => {
  pm.expect(mesas.length).to.be.above(0);
  mesas.forEach(m => pm.expect(m.operationalState).to.be.a('string'));
});
const libre = mesas.find(m => m.operationalState === 'LIBRE' && m.status === 'ACTIVE');
pm.test('hay una mesa LIBRE', () => pm.expect(libre).to.not.be.undefined);
pm.collectionVariables.set('tableId', libre.id);
pm.test('responde con ETag', () => pm.expect(pm.response.headers.get('ETag')).to.match(/^"/));
pm.collectionVariables.set('tablesEtag', pm.response.headers.get('ETag'));
"""),
    req('Lista las mesas con If-None-Match: 304 sin cuerpo', 'GET', B + '/tables', headers={'If-None-Match': '{{tablesEtag}}'}, tests="""
pm.test('304 Not Modified', () => pm.response.to.have.status(304));
pm.test('sin cuerpo', () => pm.expect(pm.response.text()).to.eql(''));
"""),
    req('Consulta el menú', 'GET', B + '/menu', tests="""
pm.test('200 OK', () => pm.response.to.have.status(200));
const p = pm.response.json().data.products;
const by = c => p.find(x => x.code === c);
pm.test('precios como texto con dos decimales', () => p.forEach(x => pm.expect(x.price.amount).to.match(/^\\d+\\.\\d{2}$/)));
pm.collectionVariables.set('sopaId', by('SOPA').id);
pm.collectionVariables.set('limonadaId', by('LIMONADA').id);
pm.test('la limonada está agotada', () => pm.expect(by('LIMONADA').availability).to.eql('SOLD_OUT'));
"""),
    req('Abre la mesa para 2 personas', 'POST', B + '/table-sessions', {'tableIds': ['{{tableId}}'], 'guestCount': 2}, headers=KEY, tests="""
pm.test('201 Created', () => pm.response.to.have.status(201));
const s = pm.response.json().data;
pm.test('sesión activa con la mesa', () => pm.expect(JSON.stringify(s)).to.include(pm.collectionVariables.get('tableId')));
pm.collectionVariables.set('tableSessionId', s.id);
"""),
    req('Envía la comanda (2 sopas)', 'POST', B + '/orders', ORDER(SOPA, '{{orderClientUuid}}'),
        headers={'Idempotency-Key': '{{orderKey}}'},
        pre="""
const uuid = require('uuid');
pm.collectionVariables.set('orderKey', uuid.v4());
pm.collectionVariables.set('orderClientUuid', uuid.v4());
""",
        tests="""
pm.test('201 Created', () => pm.response.to.have.status(201));
const o = pm.response.json().data;
pm.test('total 140.00 MXN y 2 unidades PENDING', () => {
  pm.expect(o.total).to.eql({amount: '140.00', currency: 'MXN'});
  pm.expect(o.items[0].units.length).to.eql(2);
  o.items[0].units.forEach(u => pm.expect(u.status).to.eql('PENDING'));
});
pm.collectionVariables.set('orderId', o.id);
"""),
    req('Reenvía la misma comanda con la misma Idempotency-Key', 'POST', B + '/orders',
        ORDER(SOPA, '{{orderClientUuid}}'), headers={'Idempotency-Key': '{{orderKey}}'}, tests="""
pm.test('no duplica: devuelve la misma comanda', () => {
  pm.expect(pm.response.code).to.be.oneOf([200, 201]);
  pm.expect(pm.response.json().data.id).to.eql(pm.collectionVariables.get('orderId'));
});
"""),
    req('Consulta la comanda creada', 'GET', B + '/orders/{{orderId}}', tests="""
pm.test('200 OK', () => pm.response.to.have.status(200));
pm.test('la API devuelve lo mismo que se guardó', () => {
  const o = pm.response.json().data;
  pm.expect(o.sessionId).to.eql(pm.collectionVariables.get('tableSessionId'));
  pm.expect(o.items[0].notes).to.eql('Sin cebolla');
});
"""),
]

malformados = [
    req('Cantidad como texto', 'POST', B + '/orders', ORDER([{'productId': '{{sopaId}}', 'quantity': 'dos'}]), headers=KEY,
        tests=error(422, 'VALIDATION_FAILED') + "pm.test('señala el campo', () => pm.expect(pm.response.json().error.details.fields).to.have.property('items.0.quantity'));"),
    req('Cantidad 0 (límite inferior - 1)', 'POST', B + '/orders', ORDER([{'productId': '{{sopaId}}', 'quantity': 0}]), headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
    req('Cantidad 51 (límite superior + 1)', 'POST', B + '/orders', ORDER([{'productId': '{{sopaId}}', 'quantity': 51}]), headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
    req('Comanda sin platillos', 'POST', B + '/orders', ORDER([]), headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
    req('Falta sessionId', 'POST', B + '/orders', {'clientOrderUuid': '{{$guid}}', 'items': SOPA}, headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
    req('productId que no es UUID', 'POST', B + '/orders', ORDER([{'productId': "1' OR '1'='1", 'quantity': 1}]), headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
    req('Nota de 501 caracteres', 'POST', B + '/orders', ORDER([{'productId': '{{sopaId}}', 'quantity': 1, 'notes': 'x' * 501}]), headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
    req('Sin Idempotency-Key', 'POST', B + '/orders', ORDER(SOPA), tests=error(422, 'VALIDATION_FAILED')),
    req('JSON mal formado', 'POST', B + '/orders', raw='{"sessionId": "abc", "items": [', headers=KEY, tests="""
pm.test('se rechaza con 4xx sin colapsar', () => pm.expect(pm.response.code).to.be.oneOf([400, 422]));
pm.test('error con código', () => pm.expect(pm.response.json().error.code).to.be.a('string'));
"""),
    req('Abrir mesa con 0 personas', 'POST', B + '/table-sessions', {'tableIds': ['{{tableId}}'], 'guestCount': 0}, headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
    req('Abrir mesa con 201 personas', 'POST', B + '/table-sessions', {'tableIds': ['{{tableId}}'], 'guestCount': 201}, headers=KEY, tests=error(422, 'VALIDATION_FAILED')),
]

frontend = [
    req('Mandar el precio desde el cliente (campo no permitido)', 'POST', B + '/orders',
        ORDER([{'productId': '{{sopaId}}', 'quantity': 1, 'price': '0.01'}]), headers=KEY,
        tests=error(422, 'VALIDATION_FAILED') + "pm.test('rechaza el campo price', () => pm.expect(pm.response.json().error.details.fields).to.have.property('items.0.price'));"),
    req('Pedir un producto agotado', 'POST', B + '/orders', ORDER([{'productId': '{{limonadaId}}', 'quantity': 1}]), headers=KEY, tests=error(409, 'PRODUCT_UNAVAILABLE')),
    req('Pedir un producto que no existe', 'POST', B + '/orders', ORDER([{'productId': '{{$guid}}', 'quantity': 1}]), headers=KEY, tests="""
pm.test('se rechaza (404 o 409)', () => pm.expect(pm.response.code).to.be.oneOf([404, 409, 422]));
"""),
    req('Abrir otra vez la mesa ocupada', 'POST', B + '/table-sessions', {'tableIds': ['{{tableId}}'], 'guestCount': 2}, headers=KEY, tests=error(409, 'TABLE_ALREADY_ASSIGNED')),
    req('Reusar la Idempotency-Key con otros datos', 'POST', B + '/orders', ORDER([{'productId': '{{sopaId}}', 'quantity': 5}]),
        headers={'Idempotency-Key': '{{orderKey}}'}, tests=error(409, 'IDEMPOTENCY_KEY_REUSED')),
    req('El mesero intenta generar un código de alta (permiso de gerente)', 'POST', B + '/devices/enrollment-codes', {}, tests=error(403, 'FORBIDDEN')),
    req('Sucursal que no existe', 'GET', '/branches/{{$guid}}/tables', tests="""
pm.test('403 o 404, sin datos de otra sucursal', () => pm.expect(pm.response.code).to.be.oneOf([403, 404]));
pm.test('sin data', () => pm.expect(pm.response.json()).to.not.have.property('data'));
"""),
]

tokens = [
    req('Sin token', 'GET', B + '/tables', auth=NOAUTH, tests=error(401, 'AUTHENTICATION_REQUIRED')),
    req('Token falsificado', 'GET', B + '/tables', auth={'type': 'bearer', 'bearer': [{'key': 'token', 'value': '000000000000000000000000|falso', 'type': 'string'}]}, tests=error(401)),
    req('Contraseña incorrecta', 'POST', '/auth/mobile/login',
        {'email': '{{email}}', 'password': 'no-es-la-clave', 'deviceUuid': '{{deviceUuid}}', 'deviceCredential': '{{deviceCredential}}'}, auth=NOAUTH, tests=error(401)),
    req('Credencial de dispositivo alterada', 'POST', '/auth/mobile/login',
        {'email': '{{email}}', 'password': '{{password}}', 'deviceUuid': '{{deviceUuid}}', 'deviceCredential': 'x' * 40}, auth=NOAUTH, tests=error(401)),
    req('Refresh token inventado', 'POST', '/auth/mobile/refresh', {'deviceUuid': '{{deviceUuid}}', 'refreshToken': 'y' * 64}, auth=NOAUTH, tests="""
pm.test('se rechaza con 401', () => pm.response.to.have.status(401));
"""),
    req('Rota el refresh token', 'POST', '/auth/mobile/refresh', {'deviceUuid': '{{deviceUuid}}', 'refreshToken': '{{refreshToken}}'}, auth=NOAUTH, tests="""
pm.test('200 OK', () => pm.response.to.have.status(200));
const d = pm.response.json().data;
pm.test('emite tokens nuevos', () => pm.expect(d.refreshToken).to.not.eql(pm.collectionVariables.get('refreshToken')));
pm.collectionVariables.set('oldRefreshToken', pm.collectionVariables.get('refreshToken'));
pm.collectionVariables.set('oldAccessToken', pm.collectionVariables.get('accessToken'));
pm.collectionVariables.set('accessToken', d.accessToken);
pm.collectionVariables.set('refreshToken', d.refreshToken);
"""),
    req('Reusar el refresh token rotado dentro de la gracia de 60 s', 'POST', '/auth/mobile/refresh', {'deviceUuid': '{{deviceUuid}}', 'refreshToken': '{{oldRefreshToken}}'}, auth=NOAUTH, tests="""
// Diseño: si la respuesta de la rotación se pierde en la red móvil, la app puede repetir con el token anterior
// durante 60 s (restia.auth.rotation_grace_seconds). Fuera de esa ventana se rechaza (colección token-vencido).
pm.test('se acepta dentro de la ventana de gracia', () => pm.response.to.have.status(200));
pm.collectionVariables.set('accessToken', pm.response.json().data.accessToken);
"""),
    req('Cierra la sesión', 'POST', '/auth/logout', {}, tests="""
pm.test('2xx', () => pm.expect(pm.response.code).to.be.oneOf([200, 204]));
"""),
    req('Usar el access token después de cerrar sesión', 'GET', B + '/tables', tests=error(401)),
    req('Inicia otra sesión para la prueba de token vencido', 'POST', '/auth/mobile/login',
        {'email': '{{email}}', 'password': '{{password}}', 'deviceUuid': '{{deviceUuid}}', 'deviceCredential': '{{deviceCredential}}'},
        auth=NOAUTH, tests="""
pm.test('201 Created', () => pm.response.to.have.status(201));
const d = pm.response.json().data;
pm.collectionVariables.set('refreshToken', d.refreshToken);
"""),
    req('Rota el refresh token de la segunda sesión', 'POST', '/auth/mobile/refresh', {'deviceUuid': '{{deviceUuid}}', 'refreshToken': '{{refreshToken}}'}, auth=NOAUTH, tests="""
pm.test('200 OK', () => pm.response.to.have.status(200));
const d = pm.response.json().data;
pm.collectionVariables.set('accessToken', d.accessToken);
pm.environment.set('expiringToken', d.accessToken);
pm.environment.set('oldRefreshToken', pm.collectionVariables.get('refreshToken'));
pm.environment.set('deviceUuid', pm.collectionVariables.get('deviceUuid'));
pm.environment.set('branchId', pm.collectionVariables.get('branchId'));
"""),
    req('El token nuevo funciona antes de vencer', 'GET', B + '/tables', tests="pm.test('200 OK', () => pm.response.to.have.status(200));"),
]


def collection(name, desc, folders, variables):
    return {
        'info': {'name': name, 'description': desc, 'schema': 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json'},
        'item': [{'name': n, 'item': items} for n, items in folders],
        'variable': [{'key': k, 'value': ''} for k in variables],
    }


VARS = ['deviceUuid', 'deviceCredential', 'branchId', 'accessToken', 'refreshToken', 'tableId', 'tablesEtag', 'sopaId',
        'limonadaId', 'tableSessionId', 'orderKey', 'orderClientUuid', 'orderId', 'oldRefreshToken', 'oldAccessToken']

main = collection(
    'Restia - Caja gris (Act. 4.1)',
    'Flujo App Android -> API -> MongoDB con datos válidos, malformados, validaciones del frontend saltadas y tokens no válidos.',
    [('1. Ruta feliz de la app', feliz), ('2. Datos malformados y valores límite', malformados),
     ('3. Saltar validaciones del frontend', frontend), ('4. Tokens y sesiones', tokens)],
    VARS)

vencido = collection(
    'Restia - Token vencido (Act. 4.1)',
    'Se ejecuta después de mover al pasado, directamente en MongoDB, el vencimiento del access token y la gracia del refresh token anterior.',
    [('Token vencido', [req('Usar un access token vencido', 'GET', '/branches/{{branchId}}/tables',
                            auth={'type': 'bearer', 'bearer': [{'key': 'token', 'value': '{{expiringToken}}', 'type': 'string'}]},
                            tests=error(401)),
                        req('Reusar el refresh token rotado después de la gracia', 'POST', '/auth/mobile/refresh',
                            {'deviceUuid': '{{deviceUuid}}', 'refreshToken': '{{oldRefreshToken}}'}, auth=NOAUTH,
                            tests="pm.test('se rechaza con 401', () => pm.response.to.have.status(401));")])],
    [])

os.makedirs(OUT, exist_ok=True)
for fname, data in [('caja-gris.postman_collection.json', main), ('token-vencido.postman_collection.json', vencido)]:
    with open(os.path.join(OUT, fname), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
print('ok')
