# El DNS: qué necesitas para usar el vigilante

El vigilante busca equipos en toda la red, pero solo ve los dominios de los equipos que usan tu AdGuard Home como DNS.

| Qué quieres vigilar | Qué necesitas |
|---|---|
| Una sola PC | Cambiar el DNS en esa PC. No hace falta tocar el router |
| Toda la casa | Poder cambiar el DNS que reparte el router y un equipo siempre encendido con AdGuard Home |

El script está probado solo en el primer caso.

## Comprueba si tu router lo permite

Entra al panel del router y busca los servidores DNS en la configuración de DHCP o LAN. Muchos proveedores de internet dejan esos campos bloqueados o los ocultan.

Si no puedes editarlos, pídeselo a tu proveedor:

> Quiero cambiar los servidores DNS que el router entrega a los equipos por DHCP. ¿Pueden habilitarme esa opción o darme acceso de administrador?

## Si tu proveedor no lo habilita

| Alternativa | Qué cubre | Qué hay que tener en cuenta |
|---|---|---|
| Un DNS en la nube, como [NextDNS](https://nextdns.io) | Los equipos donde lo configures | **El vigilante todavía no puede leerlo.** Hoy solo lee AdGuard Home, así que habría que adaptar el script |
| AdGuard Home reparte las direcciones (DHCP) | Casi todos los equipos | Hay que apagar el DHCP del router. [No funciona en Windows](https://github.com/AdguardTeam/AdGuardHome/wiki/DHCP), así que pide otro sistema |
| Un router propio detrás del router del proveedor | Los equipos que se conecten a él | Hay que comprarlo y mover los equipos |
| Apuntar cada equipo a tu AdGuard Home | Solo los configurados | Muchos televisores y cámaras no dejan cambiar el DNS |

El equipo siempre encendido puede ser una laptop vieja o una mini PC. Si se apaga, los equipos que dependen de él se quedan sin DNS.

## Límites y permiso

Un equipo con VPN, con DNS seguro propio o que use otro DNS por IPv6 puede saltarse el registro.

Ver los dominios de toda la casa también es ver qué visitan otras personas. Avísales y pide su permiso antes de activarlo.
