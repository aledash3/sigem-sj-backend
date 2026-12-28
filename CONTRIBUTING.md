[SIGEM-SJ](README.md) / [Documentación](README.md#documentación) / Guía de contribución

# Guía de contribución

El equipo integra las funcionalidades en `desarrollo` y prepara la entrega estable en `main`. Cada cambio pasa por un pull request. La [matriz de trazabilidad](docs/requisitos.md#trazabilidad-funcional) relaciona los siete módulos con sus responsables y revisiones.

## Flujo de trabajo

```mermaid
flowchart TB
    A["Issue y caso de aceptación"] --> B["Rama de trabajo"]
    B --> C{"PR a desarrollo"}
    C -->|Cambios solicitados| F["Corregir en la misma rama"]
    F --> B
    C -->|CI y aprobación| D(["desarrollo"])
    D -->|PR de entrega aprobado| E(["main"])
    classDef task fill:#E4EEFC,stroke:#5279A6,color:#193F64
    classDef gate fill:#FFF0CE,stroke:#B88527,color:#593D0A
    classDef done fill:#D9F4EF,stroke:#178378,color:#0A4843
    class A,B,F task
    class C gate
    class D,E done
```

Revisa el [issue del módulo](https://github.com/aledash3/sigem-sj-backend/issues?q=is%3Aissue), su responsable y el resultado esperado. Antes de empezar, comprueba tu directorio de trabajo y crea una rama desde la versión integrada. Por ejemplo, para ajustar el arqueo de caja puedes usar lo siguiente.

```bash
git status
git switch desarrollo
git pull --ff-only origin desarrollo
git switch -c fix/arqueo-caja
```

Usa nombres cortos en español con prefijos como `feat/`, `fix/`, `docs/` o `test/`. Mantén los cambios de cada rama centrados en su objetivo.

## Convenciones

- Usa `snake_case` para archivos y funciones, `PascalCase` para clases y vocabulario del negocio en español.
- Valida las entradas con Pydantic. Delega del controlador al servicio y deja las consultas en el repositorio. Consulta el [ejemplo de categorías](docs/arquitectura.md#capas-y-recorrido-de-una-petición).
- Documenta en Swagger el resumen, los permisos, la respuesta satisfactoria y los errores relevantes. Para archivos, comprueba también el tipo de contenido que recibe el cliente.
- Si una operación modifica varios módulos, comparte la sesión y delimita la transacción en el servicio que coordina la operación.
- Incluye pruebas de éxito y error. Para una corrección, reproduce primero el fallo y conserva la prueba de regresión.
- Gestiona dependencias con `uv`. Mantén fuera de Git los secretos, los datos privados y los informes personales.

### Tamaño y revisión

Separa los módulos por responsabilidad y agrupa las pruebas por comportamiento. Si un archivo supera 300 líneas, revisa si mezcla procesos distintos. Por encima de 500 líneas el CI falla. Conserva nombres descriptivos y casos de error al dividir el código.

Antes de aprobar, revisa los [avisos del CI](docs/pruebas.md#controles-del-ci) y comprueba que las pruebas fallen si cambia el resultado esperado. En operaciones con dinero o inventario verifica importes, tipo de movimiento y efectos de repetir la operación.

## Conventional Commits

Escribe un cambio lógico por commit. Sigue el formato `tipo(ámbito): descripción` con una acción concreta en español. El ámbito es opcional.

```text
feat(caja): registra la apertura de turno
fix(inventario): evita recibir dos veces la misma factura
test(ventas): comprueba el reintegro de lotes al anular
docs: actualiza la guía de instalación local
ci: verifica las recepciones simultáneas en PostgreSQL
```

## Preparar un pull request

1. Revisa `git diff` y ejecuta las [pruebas correspondientes](docs/pruebas.md#ejecución-local).
2. Sube tu rama con `git push -u origin HEAD`. Abre el PR hacia `desarrollo`.
3. En la descripción, enlaza la tarea con `Refs #5` si corresponde al issue de Caja, o usa el número real de tu tarea. Resume qué cambió y cómo reproducir el resultado.
4. Indica las pruebas ejecutadas, las limitaciones conocidas y el [apoyo de IA](docs/uso-ia.md) cuando corresponda. Pide revisión a otro integrante.

## Revisión e integración

Las ramas `desarrollo` y `main` requieren **una aprobación** y los tres controles `calidad`, `pruebas` y `construccion`. Ambas están protegidas contra eliminación y envíos forzados.

- **Autor.** Atiende las observaciones en la misma rama, explica cómo verificaste la corrección y comprueba el último commit.
- **Revisor.** Contrasta el cambio con el caso de aceptación, los permisos y el resultado de CI. Señala el archivo, el caso reproducible y el resultado esperado cuando solicites cambios.
- **Después del merge.** Verifica el resultado en la rama de destino y cierra el issue si sus criterios están satisfechos. Para la entrega conjunta, abre un PR de `desarrollo` hacia `main`.

Antes de dar una tarea por terminada, comprueba que el cambio se pueda reproducir, que Swagger coincida con la API y que la documentación conserve los enlaces a la evidencia.

---

[← Pruebas y calidad](docs/pruebas.md) · [Índice](README.md#documentación) · [Uso de inteligencia artificial →](docs/uso-ia.md)
