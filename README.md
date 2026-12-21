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
│   ├── respondedor.py   Elige api / local / hibrido según MODO (y la memoria de la API)
│   ├── memoria.py       Respuestas de la API guardadas en PostgreSQL (no se paga dos veces)
│   ├── voz.py           Voz a texto con Whisper (micrófono del chat), en tu PC
│   └── lector.py        Texto a voz con Piper: la voz propia de SISBOT
├── web/                 Frontend (HTML, CSS, JS, logos, fuentes y fotos)
│   ├── app.js           Chat, historial y ajustes
│   ├── menu.js          Login, menú en carrusel, efecto de inmersión y visor 3D
│   ├── archivos.js      Panel del administrador (documentos y PDF)
│   ├── estadisticas.js  Panel del administrador (estadísticas y preguntas sin respuesta)
│   ├── usuarios.js      Panel del administrador (crear cuentas)
│   ├── uso.js           Mide el tiempo de uso, sin identificar a nadie
│   ├── voz.js           Micrófono del chat y lectura de respuestas en voz alta
│   ├── aprender.js      "Guardar en SISBOT": el administrador guarda respuestas del chat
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

## Memoria de respuestas de la API

- **Automática:** cuando Claude responde una pregunta que se entiende sola, la respuesta se
  guarda en PostgreSQL (tabla `respuestas_api`). La misma pregunta, de cualquier estudiante, se
  responde al instante y sin costo, aunque se reinicie el servidor. La web lo indica como
  "respuesta guardada, sin costo" y la terminal muestra `[memoria] Respuesta de la API reutilizada`.
- No se guardan los "no encontré información" ni las preguntas de seguimiento ("¿y el ciclo 9?").
- Se borra todo al agregar, desactivar o eliminar un documento, y cada respuesta vence a los
  `MEMORIA_API_DIAS` días (30). `MEMORIA_API_DIAS=0` la apaga.

### Guardar en SISBOT (administrador)

En las respuestas de la API, el administrador ve el botón **Guardar en SISBOT**: revisa y
corrige la pregunta y la respuesta (puede agregar otras formas de preguntar) y se guardan
como pregunta frecuente en `data/chunks/aprendido.jsonl` y en Qdrant, sin reiniciar. Desde
ese momento el modelo local la responde directamente (sin Qwen ni API). Aparecen en
*Subir archivos* como el documento "Respuestas aprobadas por la administración"; si una
pregunta ya estaba guardada, se reemplaza.

### Panel "Lo que aprendió SISBOT" (Subir archivos)

Muestra cuántas respuestas de la API hay guardadas y cuántas consultas a la API se ahorraron,
con dos pestañas:

- **Respuestas de la API:** las guardadas solas, con cuántas veces se reutilizó cada una,
  cuándo se guardó y cuándo vence. **Borrar** quita una que esté mal.
- **Aprobadas por ti:** las guardadas con el botón del chat. **Editar** abre la misma ventana
  (si cambias la pregunta, reemplaza a la anterior) y **Eliminar** la quita de SISBOT.

## Voz (micrófono)

El chat tiene un botón 🎤 junto al cuadro de texto:

1. Tócalo y habla. La grabación termina sola cuando te callas (~1,3 s de silencio);
   también puedes tocarlo otra vez para terminar o pulsar `Esc` para cancelar.
2. El audio va a `POST /api/voz` y **Whisper** (`faster-whisper`) lo convierte en texto
   **en tu PC**: no usa la API ni el reconocimiento de Google, por eso funciona en Brave.
3. El texto se envía como una pregunta normal y, si la pregunta fue dictada, SISBOT
   lee la respuesta en voz alta. Cada respuesta tiene además un botón **Escuchar**.

- La primera vez se descarga el modelo `small` (~460 MB) al encender el servidor; la
  terminal muestra `[voz] Whisper 'small' listo ...` cuando está preparado.
- Tiempos: la terminal muestra `[voz] Audio de X s transcrito en Y s` y la consola del
  navegador (F12) `[voz] Hablaste ... · Whisper ... · primer texto ... · respuesta completa ...`.
- Opciones en el `.env`: `VOZ=false` lo apaga, `VOZ_MODELO=base` es más rápido (menos
  preciso), `VOZ_DISPOSITIVO=cpu` fuerza la CPU (por defecto `auto` usa la GPU NVIDIA si funciona, con las librerías CUDA de PyTorch).
- El navegador solo deja usar el micrófono en `localhost`/`127.0.0.1` o con HTTPS.
- **La voz de SISBOT es propia (Piper, en tu PC):** suena igual en cualquier navegador.
  En *Historial y ajustes → Voz de SISBOT* se elige entre Claude y Ald (México), Daniela
  (Argentina), Davefx y Sharvard (España), con velocidad y botón **Probar**; cada navegador
  recuerda su elección. Cada voz se descarga la primera vez que se usa (~60-110 MB).
- La terminal muestra `[lector] N caracteres en X s`. La respuesta se lee por partes: la
  primera frase suena enseguida mientras se prepara el resto.
- `LECTOR=false` en el `.env` apaga Piper; entonces se usan las voces de Windows.
  `LECTOR_VOZ` cambia la voz por defecto.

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
