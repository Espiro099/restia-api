<?php

namespace Tests\Unit;

use App\Checks\Totals;
use App\Models\OrderItem;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\TestCase;

/**
 * Caja blanca de Totals: precio de una unidad con sus opciones e impuesto incluido en el precio.
 * Cubre cada camino de unitPrice (sin opciones, con opciones, opción con descuento) y de tax/round
 * (tasa cero, redondeo hacia arriba en la mitad y la rama de montos negativos). No usa la base de datos.
 */
class TotalsTest extends TestCase
{
    private function item(string $price, ?array $modifiers): OrderItem
    {
        return (new OrderItem)->forceFill(['unit_price' => $price, 'modifiers_snapshot' => $modifiers]);
    }

    public function test_sin_opciones_el_precio_es_el_del_producto(): void
    {
        $this->assertSame('95.00', Totals::unitPrice($this->item('95', null)));
        $this->assertSame('95.00', Totals::unitPrice($this->item('95', [])));
    }

    public function test_suma_el_precio_de_cada_opcion(): void
    {
        $item = $this->item('95', [['price_delta' => '12'], ['price_delta' => '18.50']]);

        $this->assertSame('125.50', Totals::unitPrice($item));
    }

    public function test_una_opcion_puede_restar(): void
    {
        $this->assertSame('85.00', Totals::unitPrice($this->item('95', [['price_delta' => '-10']])));
    }

    /** @return array<string, array{string, string, string}> precio, tasa, impuesto esperado */
    public static function impuestos(): array
    {
        return [
            'IVA 16 exacto' => ['116.00', '0.16', '16.00'],
            'IVA 16 con redondeo' => ['95.00', '0.16', '13.10'],
            'tasa cero' => ['80.00', '0', '0.00'],
            'precio cero' => ['0.00', '0.16', '0.00'],
            'mitad: redondea hacia arriba' => ['0.05', '1', '0.02'],
            'negativo exacto' => ['-116.00', '0.16', '-16.00'],
            'negativo en la mitad: se aleja del cero' => ['-0.05', '1', '-0.02'],
            'un centavo' => ['0.01', '0.16', '0.00'],
            'monto grande' => ['999999.99', '0.16', '137931.03'],
        ];
    }

    #[DataProvider('impuestos')]
    public function test_impuesto_incluido_en_el_precio(string $price, string $rate, string $expected): void
    {
        $this->assertSame($expected, Totals::tax($price, $rate));
    }

    public function test_base_mas_impuesto_siempre_da_el_precio(): void
    {
        foreach (['0.01', '1.00', '35.00', '95.00', '207.00', '1234.56'] as $price) {
            $tax = Totals::tax($price, '0.16');
            $this->assertSame($price, bcadd(bcsub($price, $tax, 2), $tax, 2), "precio $price");
        }
    }
}
