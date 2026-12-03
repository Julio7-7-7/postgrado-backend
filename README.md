<div align="center">

# 🎓 API · Sistema de Gestión de Posgrado

**Backend del sistema de gestión administrativa y académica de la Unidad de Posgrado**
Facultad Integral del Chaco · UAGRM

<a href="https://github.com/Julio7-7-7/postgrado-backend/actions/workflows/ci.yml"><img src="https://github.com/Julio7-7-7/postgrado-backend/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
<img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=flat&logo=python&logoColor=white" />
<img src="https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white" />
<img src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat&logo=postgresql&logoColor=white" />
<img src="https://img.shields.io/badge/SQLAlchemy-D71F00?style=flat&logo=sqlalchemy&logoColor=white" />
<img src="https://img.shields.io/badge/Alembic-migraciones-1e3a8a?style=flat" />
<img src="https://img.shields.io/badge/JWT-000000?style=flat&logo=jsonwebtokens&logoColor=white" />

**247 endpoints · 44 secciones · documentación interactiva con Swagger**

[Frontend (Angular)](https://github.com/Julio7-7-7/posgrado-fich-frontend) · [Puesta en marcha](#-puesta-en-marcha) · [Probar en Swagger](#-probarlo-en-swagger) · [Consumirla desde un frontend](#-consumirla-desde-angular-u-otro-frontend)

</div>

---

## 📌 Qué hace

Es una **API REST**: expone los datos y las reglas del negocio para que cualquier cliente (una web, una app móvil u otro sistema) los consuma por HTTP. El frontend oficial está hecho en Angular, pero la API no depende de él.

| Área | Qué cubre |
|---|---|
| 🔐 Autenticación | Login en dos pasos (credenciales → rol), JWT, permisos por rol, límite de intentos y protección anti-bots |
| 📚 Académico | Programas, versiones, ediciones, módulos, horarios, docentes y escalas de calificación |
| 📝 Inscripciones | Postulación pública, requisitos por modalidad, admisión e inscripción de alumnos |
| 💳 Pagos | Planes de pago, cuotas por módulo, descuentos y becas, estado de deuda |
| 📊 Notas y reportes | Calificaciones, plazos, actas, certificados y reportes en Excel y Word |
| 🛠️ Sistema | Respaldos automáticos de la base de datos y tareas programadas |

## 🧰 Stack

- **FastAPI** + **Pydantic v2** para la API y la validación de datos
- **SQLAlchemy 2** + **PostgreSQL** como ORM y base de datos
- **Alembic** para las migraciones versionadas del esquema
- **python-jose** + **passlib/bcrypt** para JWT y contraseñas
- **APScheduler** para tareas programadas (respaldos)

---

## 🚀 Puesta en marcha

### 1. Requisitos

- Python **3.12** o superior
- PostgreSQL **14** o superior (probado con 16)
- Git

### 2. Clonar e instalar

```bash
git clone https://github.com/Julio7-7-7/postgrado-backend.git
cd postgrado-backend

python -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Crear la base de datos

```bash
createdb postgrado
# o desde psql:  CREATE DATABASE postgrado;
```

### 4. Configurar el entorno

Creá un archivo `.env` en la raíz:

```env
DATABASE_URL=postgresql://USUARIO:CLAVE@localhost:5432/postgrado
SECRET_KEY=una-clave-larga-y-secreta
ALLOWED_ORIGINS=http://localhost:4200
RATE_LIMIT_DISABLED=1
```

| Variable | Para qué sirve |
|---|---|
| `DATABASE_URL` | Conexión a PostgreSQL |
| `SECRET_KEY` | Firma de los tokens JWT |
| `ALLOWED_ORIGINS` | Frontends que pueden consumir la API (separados por coma) |
| `RATE_LIMIT_DISABLED` | `1` para desactivar el límite de intentos en desarrollo |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Duración del token (por defecto 480) |
| `TURNSTILE_SECRET_KEY` | Anti-bots de Cloudflare. Si se deja vacío, se omite en local |

### 5. Crear las tablas y cargar datos iniciales

```bash
alembic upgrade head    # crea el esquema completo con las migraciones
python seed.py          # carga catálogos, roles, permisos y un usuario administrador
```

El seed crea un usuario administrador: `admin@ejemplo.com` / `cambiar-esta-clave`. Para usar otros datos, definí `SEED_ADMIN_EMAIL` y `SEED_ADMIN_PASSWORD` antes de correrlo. **Cambiá la clave antes de usarlo en un entorno real.**

### 6. Levantar el servidor

```bash
uvicorn main:app --reload
```

La API queda en **http://localhost:8000** y la documentación en **http://localhost:8000/docs**.

---

## 🧪 Probarlo en Swagger

FastAPI genera la documentación sola, a partir del código. En `/docs` se ven todos los endpoints, sus parámetros y sus respuestas, y se pueden probar desde el navegador.

<p align="center"><img src="docs/img/swagger.png" width="90%" alt="Swagger UI de la API" /></p>

**1. Iniciar sesión.** En `POST /auth/login`, tocá *Try it out*, poné el correo y la contraseña y ejecutá. La API devuelve los roles del usuario:

<p align="center"><img src="docs/img/login.png" width="90%" alt="Login con respuesta 200" /></p>

**2. Elegir el rol.** En `POST /auth/seleccionar-rol` enviá el `id_usuario` y el `id_rol`. La respuesta trae el `access_token`.

**3. Autorizar.** Tocá **Authorize** (arriba a la derecha), pegá el token y listo: los endpoints protegidos (🔒) ya responden.

**4. Probar cualquier endpoint.** Por ejemplo, `GET /programas/` devuelve los programas con su tipo, modalidades y requisitos anidados:

<p align="center"><img src="docs/img/programas.png" width="90%" alt="GET /programas/ con respuesta 200" /></p>

> También está la documentación alternativa en **/redoc** y el contrato completo en **/openapi.json**.

---

## 🔌 Consumirla desde Angular u otro frontend

Como es una API REST con JSON, se consume igual desde Angular, React, Vue, Flutter, una app móvil o Postman. Solo hay que hacer dos cosas:

**1. Permitir el origen del frontend** en `ALLOWED_ORIGINS` (por ejemplo `http://localhost:4200` para Angular o `http://localhost:5173` para Vite).

**2. Enviar el token** en cada petición protegida:

```
Authorization: Bearer <access_token>
```

**Ejemplo en Angular** (interceptor que agrega el token a todas las peticiones):

```ts
// auth.interceptor.ts
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const token = localStorage.getItem('token');
  return next(token ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req);
};

// app.config.ts
provideHttpClient(withInterceptors([authInterceptor]));

// cualquier servicio
this.http.get<Programa[]>('http://localhost:8000/programas/');
```

**Ejemplo con `fetch`** (React, Vue o JavaScript puro):

```js
const res = await fetch('http://localhost:8000/programas/', {
  headers: { Authorization: `Bearer ${token}` },
});
const programas = await res.json();
```

> 💡 Para generar los modelos y servicios del cliente automáticamente, se puede usar el contrato `/openapi.json` con herramientas como **OpenAPI Generator**.

---

## ✅ Pruebas y CI

Cada push a `main` y cada pull request pasan por **GitHub Actions** ([`ci.yml`](.github/workflows/ci.yml)):

1. Levanta un **PostgreSQL 16** limpio.
2. Aplica **todas las migraciones desde cero** con Alembic (si una migración se rompe, se detecta acá y no en producción).
3. Carga el seed y levanta la API.
4. Corre las pruebas de [`tests/`](tests/): login correcto e incorrecto, rechazo sin token o con token inválido, endpoints protegidos respondiendo y cabeceras de seguridad.

Para correrlas en local, con la API levantada:

```bash
pip install pytest
pytest -v
```

---

## 🗂️ Estructura

```
├── main.py              # Arranque de la app, CORS y middlewares
├── database.py          # Conexión a PostgreSQL
├── dependencies.py      # JWT y usuario actual
├── permiso_dependencias.py  # Control de permisos por rol
├── rate_limiter.py      # Límite de intentos
├── turnstile.py         # Anti-bots (Cloudflare Turnstile)
├── scheduler.py         # Tareas programadas
├── backups_service.py   # Respaldos de la base de datos
├── models/              # Modelos SQLAlchemy (tablas)
├── schemas/             # Esquemas Pydantic (entrada y salida)
├── routers/             # Endpoints agrupados por área
├── migrations/          # Migraciones de Alembic
├── tests/               # Pruebas de humo de la API (corren en CI)
└── seed.py              # Datos iniciales
```

---

<div align="center">

Desarrollado por **[Julio César Toledo Vaca](https://github.com/Julio7-7-7)** · [LinkedIn](https://www.linkedin.com/in/julio-cesar-toledo-vaca)

</div>
