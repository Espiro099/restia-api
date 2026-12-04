<?php

namespace Tests\Unit;

use App\Exceptions\DomainConflict;
use App\Models\Branch;
use App\Support\Floor;
use Illuminate\Http\Request;
use Illuminate\Support\Carbon;
use MongoDB\BSON\Decimal128;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Component\HttpKernel\Exception\NotFoundHttpException;
use Tests\TestCase;

/**
 * Caja blanca de Floor: fecha operativa con hora de corte, dinero, UUID de la ruta, If-Match e
 * If-None-Match. Cada prueba recorre una rama de los if y de las expresiones regulares.
 */
class FloorTest extends TestCase
{
    private function branch(?string $timezone, ?string $cutoff): Branch
    {
        return (new Branch)->forceFill(['timezone' => $timezone, 'business_day_cutoff' => $cutoff]);
    }

    private function request(array $headers): Request
    {
        $request = Request::create('/api/v1/x');
        foreach ($headers as $k => $v) {
            $request->headers->set($k, $v);
        }

        return $request;
    }

    public function test_antes_del_corte_cuenta_como_el_dia_anterior(): void
    {
        // 03:59 en Guadalajara (UTC-6): todavía es la operación del día 19.
        $at = Carbon::parse('2026-11-20T09:59:00Z');
        $this->assertSame('2026-11-19', Floor::businessDate($this->branch('America/Mexico_City', '04:00'), $at));
    }

    public function test_en_el_corte_exacto_empieza_el_dia(): void
    {
        $at = Carbon::parse('2026-11-20T10:00:00Z');
        $this->assertSame('2026-11-20', Floor::businessDate($this->branch('America/Mexico_City', '04:00'), $at));
    }

    public function test_sin_zona_ni_corte_usa_los_valores_por_omision(): void
    {
        config(['restia.floor.business_day_cutoff' => '04:00']);
        $this->assertSame('2026-11-19', Floor::businessDate($this->branch(null, null), Carbon::parse('2026-11-20T09:00:00Z')));
        $this->assertSame('2026-11-20', Floor::businessDate($this->branch(null, null), Carbon::parse('2026-11-20T18:00:00Z')));
    }

    public function test_dinero_con_dos_decimales_y_moneda(): void
    {
        $this->assertSame(['amount' => '0.00', 'currency' => 'MXN'], Floor::money(null));
        $this->assertSame(['amount' => '12.50', 'currency' => 'USD'], Floor::money('12.5', 'USD'));
        $this->assertSame(['amount' => '3.00', 'currency' => 'MXN'], Floor::money(new Decimal128('3')));
        $this->assertSame(['amount' => '7.00', 'currency' => 'MXN'], Floor::money(7));
    }

    public function test_decimal_trunca_a_dos_decimales(): void
    {
        $this->assertSame('7.45', (string) Floor::decimal('7.456'));
    }

    public function test_uuid_valido_en_minusculas_e_invalido_como_404(): void
    {
        $this->assertSame('6f1c2a9e-0b7d-4c55-9a51-2f4b8e1d3c70', Floor::uuid('6F1C2A9E-0B7D-4C55-9A51-2F4B8E1D3C70'));
        $this->expectException(NotFoundHttpException::class);
        Floor::uuid('no-es-un-uuid');
    }

    /** @return array<string, array{string, int}> */
    public static function versionesValidas(): array
    {
        return [
            'con comillas' => ['"8"', 8],
            'débil' => ['W/"8"', 8],
            'sin comillas' => ['8', 8],
            'comprimido br' => ['"8-br"', 8],
            'comprimido gzip' => ['W/"8-gzip"', 8],
            'límite de 10 dígitos' => ['"1234567890"', 1234567890],
            'espacios alrededor' => ['  "3"  ', 3],
        ];
    }

    #[DataProvider('versionesValidas')]
    public function test_if_match_valido(string $header, int $version): void
    {
        $this->assertSame($version, Floor::ifMatch($this->request(['If-Match' => $header])));
    }

    public function test_if_match_ausente_es_version_required(): void
    {
        try {
            Floor::ifMatch($this->request([]));
            $this->fail('Debió lanzar DomainConflict');
        } catch (DomainConflict $e) {
            $this->assertSame('VERSION_REQUIRED', $e->errorCode);
        }
    }

    /** @return array<string, array{string}> */
    public static function versionesInvalidas(): array
    {
        return [
            'cero' => ['"0"'],
            'texto' => ['"abc"'],
            'negativo' => ['"-1"'],
            '11 dígitos' => ['"12345678901"'],
            'otro sufijo' => ['"8-xz"'],
            'decimal' => ['"1.5"'],
        ];
    }

    #[DataProvider('versionesInvalidas')]
    public function test_if_match_invalido_es_version_conflict(string $header): void
    {
        try {
            Floor::ifMatch($this->request(['If-Match' => $header]));
            $this->fail('Debió lanzar DomainConflict');
        } catch (DomainConflict $e) {
            $this->assertSame('VERSION_CONFLICT', $e->errorCode);
        }
    }

    public function test_version_etag_entre_comillas(): void
    {
        $this->assertSame('"8"', Floor::versionEtag(8));
        $this->assertSame(8, Floor::ifMatch($this->request(['If-Match' => Floor::versionEtag(8)])));
    }

    public function test_etag_sin_if_none_match_responde_200(): void
    {
        $response = Floor::withEtag($this->request([]), ['a' => 1], etag: '"abc"');
        $this->assertSame(200, $response->getStatusCode());
        $this->assertSame('"abc"', $response->headers->get('ETag'));
    }

    public function test_etag_calculado_es_estable(): void
    {
        $a = Floor::withEtag($this->request([]), ['a' => 1])->headers->get('ETag');
        $b = Floor::withEtag($this->request([]), ['a' => 1])->headers->get('ETag');
        $c = Floor::withEtag($this->request([]), ['a' => 2])->headers->get('ETag');
        $this->assertSame($a, $b);
        $this->assertNotSame($a, $c);
        $this->assertMatchesRegularExpression('/^"[0-9a-f]{32}"$/', $a);
    }

    /** @return array<string, array{string, int}> */
    public static function ifNoneMatch(): array
    {
        return [
            'igual' => ['"abc"', 304],
            'comodín' => ['*', 304],
            'débil' => ['W/"abc"', 304],
            'comprimido' => ['"abc-gzip"', 304],
            'en una lista' => ['"zzz", "abc"', 304],
            'distinto' => ['"zzz"', 200],
        ];
    }

    #[DataProvider('ifNoneMatch')]
    public function test_if_none_match(string $header, int $status): void
    {
        $response = Floor::withEtag($this->request(['If-None-Match' => $header]), ['a' => 1], etag: '"abc"');
        $this->assertSame($status, $response->getStatusCode());
    }
}
