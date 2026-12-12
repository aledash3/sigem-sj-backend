# Diseño del backend

Resumen de la SDD T02_02 v1.0, secciones 5 a 7. La T02_03 admite FastAPI. El equipo propone usar Python y FastAPI para la API en lugar de Node.js y Express. Así se conserva el diseño por capas y se genera la documentación OpenAPI a partir de los esquemas.

## Recorrido de una petición

Al recibir una categoría, el controlador acepta un esquema de Pydantic y delega la operación al servicio. El servicio aplica la regla de unicidad y el repositorio trabaja con el modelo de SQLAlchemy. El controlador convierte el resultado o el error de negocio en una respuesta HTTP.

| Ruta | Responsabilidad |
| --- | --- |
| `app/main.py` | Registrar los controladores y preparar la aplicación. |
| `app/config.py` y `app/database.py` | Leer la configuración y facilitar una sesión por solicitud. |
| `app/controllers/` | Definir rutas, códigos HTTP y documentación de Swagger. |
| `app/schemas/` | Validar los datos de entrada y definir las respuestas. |
| `app/services/` | Aplicar las reglas del negocio y coordinar las operaciones. |
| `app/models/` | Representar tablas, relaciones y restricciones. |
| `app/repositories/` | Consultar y guardar datos. |
| `tests/` | Comprobar reglas y rutas sin modificar los datos de desarrollo. |

## Decisiones para los próximos módulos

1. **DA-01.** Usar un identificador único de origen para evitar cobros duplicados al sincronizar ventas.
2. **DA-02.** Persistir importes decimales exactos y guardar venta, detalle, stock y saldo en una transacción de PostgreSQL. Usar la zona horaria de Ecuador.
3. **DA-03.** Verificar permisos en la API y registrar cambios sensibles en una bitácora inmutable.
4. **DA-04.** Separar las consultas de reportes de las operaciones de escritura sobre la misma base.
5. **DA-05.** Procesar los comprobantes pendientes del SRI por separado para que una interrupción del servicio no bloquee el cobro.

La base inicial usa dos contenedores locales, uno para la API y otro para PostgreSQL. El ejemplo de categorías todavía no implementa autenticación ni integra servicios externos.
