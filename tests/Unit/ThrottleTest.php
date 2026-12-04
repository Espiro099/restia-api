<?php

namespace Tests\Unit;

use App\Support\Throttle;
use Illuminate\Http\Exceptions\ThrottleRequestsException;
use Illuminate\Support\Facades\RateLimiter;
use Tests\TestCase;

/**
 * Caja blanca de Throttle con un doble de prueba: RateLimiter se reemplaza por un mock de Mockery, así que
 * la prueba no usa caché ni reloj reales y controla qué responde el limitador en cada rama.
 */
class ThrottleTest extends TestCase
{
    private function key(string $k): string
    {
        return 'restia:'.hash('sha256', $k);
    }

    public function test_bajo_el_limite_cuenta_el_intento_sin_avisar(): void
    {
        RateLimiter::shouldReceive('tooManyAttempts')->once()->with($this->key('login|a'), 5)->andReturn(false);
        RateLimiter::shouldReceive('hit')->once()->with($this->key('login|a'), 60)->andReturn(3);
        $called = 0;

        Throttle::hit('login|a', 5, function () use (&$called) {
            $called++;
        });

        $this->assertSame(0, $called);
    }

    public function test_el_intento_que_alcanza_el_limite_avisa_una_vez(): void
    {
        RateLimiter::shouldReceive('tooManyAttempts')->once()->andReturn(false);
        RateLimiter::shouldReceive('hit')->once()->andReturn(5);
        $called = 0;

        Throttle::hit('login|a', 5, function () use (&$called) {
            $called++;
        });

        $this->assertSame(1, $called);
    }

    public function test_sin_aviso_alcanzar_el_limite_no_falla(): void
    {
        RateLimiter::shouldReceive('tooManyAttempts')->once()->andReturn(false);
        RateLimiter::shouldReceive('hit')->once()->andReturn(5);

        Throttle::hit('login|a', 5);
        $this->addToAssertionCount(1);
    }

    public function test_excedido_responde_429_con_retry_after(): void
    {
        RateLimiter::shouldReceive('tooManyAttempts')->once()->andReturn(true);
        RateLimiter::shouldReceive('availableIn')->once()->andReturn(42);
        RateLimiter::shouldReceive('hit')->never();

        try {
            Throttle::hit('login|a', 5);
            $this->fail('Debió responder 429');
        } catch (ThrottleRequestsException $e) {
            $this->assertSame(429, $e->getStatusCode());
            $this->assertSame('42', $e->getHeaders()['Retry-After']);
        }
    }

    public function test_retry_after_nunca_es_cero(): void
    {
        RateLimiter::shouldReceive('tooManyAttempts')->once()->andReturn(true);
        RateLimiter::shouldReceive('availableIn')->once()->andReturn(0);

        try {
            Throttle::hit('login|a', 5);
            $this->fail('Debió responder 429');
        } catch (ThrottleRequestsException $e) {
            $this->assertSame('1', $e->getHeaders()['Retry-After']);
        }
    }
}
