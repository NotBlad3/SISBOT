# SISBOT — Asistente de Ingeniería de Sistemas (UNS)

Chatbot que responde preguntas sobre los documentos oficiales de la EPISI
(TUSNE, trámites, FUT, calendario, horarios, malla curricular, reglamentos)
usando búsqueda en Qdrant y Claude (o un modelo local con Ollama), citando
siempre sus fuentes.

## Estructura

```
chatbot-uns/
├── servidor.py          Interfaz web  → http://127.0.0.1:8000
├── consola.py           Chat en la terminal (usa MODO; --busqueda: solo fragmentos)
├── usuarios.py          Lista las cuentas y cambia contraseñas olvidadas
├── iniciar_sisbot.bat   Enciende Docker, instala lo que falte y abre el servidor
├── cargar_chunks.py     Carga data/chunks/*.jsonl en Qdrant
├── evaluar.py           Mide la precisión del buscador con preguntas de prueba
├── sisbot/              Lógica del bot
│   ├── config.py        Configuración (.env, rutas, modelo de embeddings)
│   ├── analisis.py      Analiza la pregunta: ciclo, códigos, artículos, intención, asignatura
│   ├── buscador.py      Búsqueda híbrida (semántica + BM25 + reranker) sobre Qdrant
│   ├── pdf.py           Convierte un PDF con texto en fragmentos
│   ├── documentos.py    Documentos de SISBOT: agregar PDF, desactivar, eliminar
│   ├── estadisticas.py  Preguntas frecuentes, actividad diaria y tiempo de uso
│   ├── pendientes.py    Preguntas que SISBOT no supo responder
│   ├── usuarios.py      Cuentas y sesiones (PostgreSQL)
│   ├── fuentes.py       Citas, metadatos y extractos de los fragmentos
│   ├── horarios.py      Respuestas directas de horario y docente
│   ├── aulas.py         "¿Dónde queda...?": respuesta directa y botón "Ver camino en 3D"
│   ├── respuesta.py     Respuesta común de todos los modos e historial de la consola
│   ├── claude.py        Cliente de Claude con la herramienta de búsqueda
│   ├── local.py         Respuestas con un modelo local (Ollama), sin API
│   └── respondedor.py   Elige api / local / hibrido según MODO
├── web/                 Frontend (HTML, CSS, JS, logos, fuentes y fotos)
│   ├── app.js           Chat, historial y ajustes
│   ├── menu.js          Login, menú en carrusel, efecto de inmersión y visor 3D
│   ├── archivos.js      Panel del administrador (documentos y PDF)
│   ├── estadisticas.js  Panel del administrador (estadísticas y preguntas sin respuesta)
│   ├── usuarios.js      Panel del administrador (crear cuentas)
│   ├── uso.js           Mide el tiempo de uso, sin identificar a nadie
│   └── edificio3d.js    Maqueta 3D ya compilada (se genera desde modelo3d/)
├── modelo3d/            Código editable de la maqueta 3D de la EPISI
├── respaldo/            Versión anterior del frontend
├── data/chunks/         Documentos preprocesados (.jsonl)
├── data/aulas.json      Aulas: nombre, piso e indicaciones (lo usan el chat y la maqueta 3D)
├── pruebas/             Pruebas automáticas (ver pruebas/README.md)
├── recargar_datos.bat   Recarga todos los chunks en Qdrant (--completo)
├── probar_chatbot.bat   Corre las pruebas contra el servidor encendido
├── fase1_*.bat, fase2_*.bat  Pruebas en Docker aislado (preparar / correr)
├── docker-compose.yml   Qdrant y PostgreSQL (cuentas)
├── docker-compose.pruebas.yml  Entorno aislado de pruebas
├── Dockerfile           Imagen del chatbot (para las pruebas en Docker)
├── requirements.txt
└── .env.example         Plantilla de configuración
```

## Puesta en marcha

```powershell
docker compose up -d                          # 1. Qdrant y base de datos de usuarios (antes crea el .env del paso 3)
.\venv\Scripts\pip install -r requirements.txt  # 2. Dependencias (solo la primera vez)
copy .env.example .env                        # 3. Configuración: ANTHROPIC_API_KEY y POSTGRES_PASSWORD
.\venv\Scripts\python.exe cargar_chunks.py    # 4. Cargar documentos (solo si hay nuevos)
.\venv\Scripts\python.exe servidor.py         # 5. Abrir http://127.0.0.1:8000
```

Si agregas o cambias archivos en `data/chunks/`, vuelve a ejecutar
`cargar_chunks.py` y reinicia `servidor.py`.

## Cuentas de usuario

Para usar SISBOT hay que iniciar sesión. Las cuentas de estudiante las crea el administrador en
**Historial y ajustes → Crear usuario**. Se guardan en PostgreSQL
(contenedor `sisbot-db`, volumen `usuarios_db`): sobreviven a reinicios, pero
`docker compose down -v` las borra.

- Las contraseñas no se guardan, solo su hash (scrypt con sal).
- La sesión dura `SESION_DIAS` (7) en una cookie que el JavaScript no puede leer.
- Tras 6 intentos fallidos hay que esperar 5 minutos.
- Ver cuentas: `.\venv\Scripts\python.exe usuarios.py`
- Contraseña olvidada: `.\venv\Scripts\python.exe usuarios.py clave <usuario>`
- `POSTGRES_PASSWORD` solo se aplica al crear la base; cambiarla después en el `.env` no la cambia.
- Al publicar con HTTPS pon `COOKIE_SEGURA=true`.
- Pruebas automáticas contra tu servidor: arráncalo con `EXIGIR_LOGIN=false`.

## Administrador

Hay una sola cuenta de administrador. El servidor la crea la primera vez con `ADMIN_USUARIO`
y `ADMIN_CLAVE` del `.env`; la base de datos no permite una segunda y desde la web nadie
puede registrarse con ese rol. Se entra con "Entrar como administrador".

- Para entregar la cuenta a otra persona, cambia la contraseña:
  `.\venv\Scripts\python.exe usuarios.py clave admin.sisbot` (cierra las sesiones abiertas).
  Cambiar `ADMIN_CLAVE` después de creada la cuenta no tiene efecto.
- **Subir archivos:** muestra todo lo que sabe SISBOT y agrega PDF con texto (no escaneados).
  El PDF se corta en fragmentos, se revisa en una vista previa y queda disponible al
  aprobarlo, sin reiniciar. No usa la API.
- **Estadísticas:** tiempo promedio por visita, preguntas por día, preguntas frecuentes y preguntas
  sin respuesta de todos los usuarios, sin guardar quién hizo cada cosa.
- **Preguntas sin respuesta:** lista lo que SISBOT no supo contestar, con las más repetidas
  primero y sin guardar quién preguntó. "Probar de nuevo" repite la pregunta (en modo `api` o
  `hibrido` puede gastar API). Si una resuelta vuelve a fallar, regresa sola a pendientes.
- Los PDF quedan en `data/subidos/` y sus fragmentos en `data/chunks/subido_*.jsonl`.
- Desactivar un documento no lo borra (`data/desactivados.json`). Solo se eliminan los subidos.

## Modos de respuesta (variable `MODO` en el `.env`)

| MODO | Quién redacta la respuesta | Costo |
|------|----------------------------|-------|
| `api` (por defecto) | Claude (API de Anthropic) | Se paga por pregunta |
| `local` | Modelo local con Ollama, en tu PC | Gratis |
| `hibrido` | Local si la búsqueda encuentra evidencia clara; Claude solo para el resto | Mucho menor |

En la consola, `python consola.py --busqueda` muestra solo los fragmentos
encontrados (sin ningún modelo), útil para revisar la búsqueda.
La respuesta en la web indica quién respondió ("API de Claude" o "modelo local").

### Preparar el modo local o híbrido (una sola vez)

1. Instala Ollama desde https://ollama.com y ábrelo.
2. Descarga el modelo (unos 4.7 GB; necesita ~8 GB de RAM libres):
   ```powershell
   ollama pull qwen2.5:7b
   ```
   En una PC con poca RAM usa `qwen2.5:3b` y pon `OLLAMA_MODELO=qwen2.5:3b` en el `.env`.
3. Pon `MODO=hibrido` (o `MODO=local`) en el `.env` y reinicia `servidor.py`.

La primera vez también se descarga el reranker (~470 MB). Si Ollama no está
abierto, el bot no se cae: muestra el fragmento más relevante sin redactarlo.

## Precisión del buscador

Además de la búsqueda semántica + BM25, el buscador:

- **Reconoce la asignatura** nombrada en la pregunta, aunque esté abreviada o
  mal escrita ("ing sofware 2" → Ingeniería de Software II) y castiga los
  cursos parecidos (Software I, Arquitectura de Software). Si la pregunta es
  ambigua ("base de datos"), avisa que hay varias.
- **Reordena** los mejores candidatos con un reranker local (cross-encoder).
- **Corta** los resultados que quedan muy por debajo del mejor, en vez de
  mostrar siempre 5.

Para medir cualquier cambio:

```powershell
.\venv\Scripts\python.exe evaluar.py       # resumen: acierto@1, acierto@3, precisión
.\venv\Scripts\python.exe evaluar.py -v    # detalle por pregunta
```

Agrega a `PRUEBAS` en `evaluar.py` las preguntas reales que fallen.

## Velocidad de respuesta (modo local e híbrido)

- **Respuesta en vivo:** la web usa `/api/chat/stream` y muestra el texto mientras Qwen lo
  escribe; el primer texto aparece en ~1 s aunque la respuesta completa tarde más.
- **Respuesta directa:** si la pregunta coincide claramente con una pregunta frecuente
  (`faq_coloquial.jsonl` o `sisbot_identidad.jsonl`), se muestra su respuesta escrita sin
  usar Qwen. Umbral: `RESPUESTA_DIRECTA_MINIMA` (0 la desactiva).
- **Caché:** la misma pregunta se responde al instante durante `CACHE_MINUTOS` (60).
- La terminal muestra cuánto tarda cada parte: `[local] Búsqueda 0.4 s ...` y `[local] Qwen 2.8 s.`
- Ollama usa la tarjeta NVIDIA si los drivers están instalados: compruébalo con `ollama ps`
  (columna PROCESSOR = `100% GPU`).

## Preguntas coloquiales y sobre el propio bot

Además de los documentos oficiales, `data/chunks/` tiene dos archivos escritos a mano:

- `sisbot_identidad.jsonl` — quién es SISBOT, qué puede y no puede hacer, de dónde saca la
  información, privacidad y quién lo creó ("¿quién eres?", "¿eres ChatGPT?").
- `faq_coloquial.jsonl` — las preguntas más comunes con las palabras de los estudiantes
  ("cuánto pago si jalo un curso", "jefe de la carrera") y su respuesta tomada del documento
  oficial, que se cita en `Fuente original` y en `metadata.derivado_de`.

Si cambia un dato oficial (nuevo semestre, nuevo director, nuevos montos), actualiza también
la pregunta frecuente que lo repite. Los saludos y agradecimientos ("hola", "gracias") se
responden al instante sin buscar ni usar el modelo.

Después de agregar o editar chunks: `python cargar_chunks.py --completo` (recalcula todo; sin
`--completo` solo agrega los chunks nuevos y no actualiza los editados).

## Pruebas automáticas

Plan de pruebas, golden dataset y entorno Docker aislado en
[`pruebas/README.md`](pruebas/README.md).
