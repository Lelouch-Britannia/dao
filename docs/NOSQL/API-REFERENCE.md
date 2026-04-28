# NoSQL DAO — API Reference

> **Audience**: LLMs, developers integrating `daolib` for MongoDB.
> Read this doc to understand the full API surface without reading source code.

---

## Table of Contents

- [Installation](#installation)
- [Architecture in One Paragraph](#architecture-in-one-paragraph)
- [Quick Start](#quick-start)
- [Configuration — `NoSQLConnectionEntry`](#configuration--nosqlconnectionentry)
- [Connector — `MongoConnector`](#connector--mongoconnector)
- [Extending — `AbstractNoSQLConnector`](#extending--abstractnosqlconnector)
- [Driver — `MongoDriver`](#driver--mongodriver)
- [DAO Layer](#dao-layer)
- [Error Handling](#error-handling)
- [Constants & Enums](#constants--enums)
- [Full Integration Example](#full-integration-example)

---

## Installation

```bash
uv add daolib            # core (Motor + PyMongo included)
uv add daolib[mongodb]   # adds Beanie ODM (required for Document models)
uv add daolib[all]       # all extras
```

**Runtime dependencies:**

| Package | Role |
|---------|------|
| `motor` | Async MongoDB driver (always required) |
| `pymongo` | PyMongo base layer (always required) |
| `beanie` | ODM layer — optional, install via `[mongodb]` extra |

---

## Architecture in One Paragraph

`daolib` NoSQL follows a **Driver → Connector → DAO** layered pattern.
The **Driver** (`MongoDriver`) creates the raw `AsyncIOMotorClient`.
The **Connector** (`MongoConnector`) is a process-level singleton that owns
the client lifecycle: config loading, ping, Beanie ODM init, and shutdown.
The **DAO** layer is your own Beanie `Document` subclasses — no `BaseSqlDao`
equivalent exists because Beanie models ARE the DAO. There is no decorator
injection needed (`@InjectConnection` is SQL-only); Beanie's `init_beanie()`
globally binds all models to the Motor database at startup.

```
Your App
  └─ await connector.init()        # once at startup
       ├─ read_and_load_config()   # your implementation
       ├─ MongoDriver.connect()    # creates AsyncIOMotorClient
       ├─ client.admin.ping()      # fail-fast health check
       └─ init_beanie(...)         # binds Document models globally

# Then anywhere in your code:
await MyDocument.find_one(...)     # Beanie handles the connection
```

---

## Quick Start

```python
import asyncio
import os
from beanie import Document
from daolib.drivers.nosql.config import NoSQLConnectionEntry
from daolib.drivers.nosql.connector import AbstractNoSQLConnector
from daolib.drivers.nosql.mongo_connector import MongoConnector


# 1. Define your Beanie Document models (these ARE your DAOs)
class User(Document):
    name: str
    email: str

    class Settings:
        name = "users"  # MongoDB collection name


# 2. Implement the Helper: provides config to the Connector
class AppMongoConnector(MongoConnector):
    def read_and_load_config(self) -> NoSQLConnectionEntry:
        return NoSQLConnectionEntry(
            username=os.environ["MONGO_USER"],
            password=os.environ["MONGO_PASS"],
            host=os.environ["MONGO_HOST"],
            database=os.environ["MONGO_DB"],
        )


# 3. Initialize once at startup
async def main():
    connector = AppMongoConnector(document_models=[User])
    await connector.init()

    # 4. Use Beanie directly — no connection passing needed
    user = await User.find_one(User.email == "alice@example.com")
    await User(name="Bob", email="bob@example.com").insert()

    connector.close()
```

---

## Configuration — `NoSQLConnectionEntry`

**Module**: `daolib.drivers.nosql.config`

Plain dataclass that carries all MongoDB connection parameters.
Built by your `read_and_load_config()` implementation.

```python
@dataclass
class NoSQLConnectionEntry:
    username: str
    password: str
    host: str
    database: str
    port: int = 27017
    min_pool_size: int = 10
    max_pool_size: int = 50
    server_selection_timeout_ms: int = 5000
    use_srv: bool = False   # True → mongodb+srv:// (Atlas)
    use_ssl: bool = False   # True → TLS enabled
```

**Field reference:**

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `username` | str | — | MongoDB username |
| `password` | str | — | Password (redacted in all logs and `repr`) |
| `host` | str | — | Hostname or Atlas cluster hostname |
| `database` | str | — | Target database name |
| `port` | int | 27017 | Port (ignored when `use_srv=True`) |
| `min_pool_size` | int | 10 | Motor pool minimum connections |
| `max_pool_size` | int | 50 | Motor pool maximum connections |
| `server_selection_timeout_ms` | int | 5000 | Timeout before `ServerSelectionTimeoutError` |
| `use_srv` | bool | False | Use `mongodb+srv://` (required for Atlas) |
| `use_ssl` | bool | False | Enable TLS/SSL |

**Properties:**

| Property | Returns | Description |
|----------|---------|-------------|
| `connection_string` | `str` | Full URI (credentials URL-encoded). Never log this. |
| `safe_host_label` | `str` | Log-safe host only — `"host.example.com"` or `"host.example.com (srv)"` |

**Security**: `__repr__` redacts password. Always use `safe_host_label` in logs.

---

## Connector — `MongoConnector`

**Module**: `daolib.drivers.nosql.mongo_connector`

Process-level singleton. Controls the full connection lifecycle.
**You must subclass it** and implement `read_and_load_config()`.

### Singleton Behaviour

```python
a = AppMongoConnector()
b = AppMongoConnector()
assert a is b  # True — always the same instance
```

First `__init__` wins. Subsequent instantiations return the same object.
All subclasses share the same singleton — only one MongoDB database
per process is supported by design.

### Constructor

```python
MongoConnector(document_models: list[type] | None = None)
```

| Parameter | Type | Description |
|-----------|------|-------------|
| `document_models` | `list[type] \| None` | Beanie `Document` subclasses to bind at init. Pass `None` if using Motor directly without Beanie. |

### Methods

#### `await init() → None`

Idempotent async startup sequence. Safe to call multiple times — only
runs if not already initialized.

**Sequence:**

1. Calls `read_and_load_config()` (your implementation)
2. Creates `AsyncIOMotorClient` via `MongoDriver`
3. Pings `admin` database — **fail-fast**, raises immediately on failure
4. If `document_models` provided: calls `init_beanie()` to bind models

**Raises:**

| Exception | Trigger |
|-----------|---------|
| `MongoConnectionException(CONF_INVALID)` | Bad URI or config |
| `MongoConnectionException(NET_TIMEOUT)` | Ping timed out |
| `MongoConnectionException(NET_UNREACHABLE)` | Host unreachable |
| `MongoConnectionException(AUTH_FAILURE)` | Bad credentials |
| `MongoODMException(ODM_INIT_FAIL)` | Beanie model registration failed |

```python
connector = AppMongoConnector(document_models=[User, Post])
await connector.init()  # raises on any failure — never silently continues
```

---

#### `get_client() → AsyncIOMotorClient`

Returns the raw Motor client. Raises if called before `init()`.

```python
client = connector.get_client()
collection = client["mydb"]["users"]
```

**Raises**: `MongoConnectionException(NET_UNREACHABLE)` if not initialized.

---

#### `get_database() → AsyncIOMotorDatabase`

Returns the Motor database object for the configured `database` name.
Equivalent to `client[database_name]`.

```python
db = connector.get_database()
result = await db["raw_collection"].find_one({"_id": some_id})
```

**Raises**: `MongoConnectionException` if not initialized or config missing.

---

#### `database_name → str` *(property)*

Returns the database name string from config.

**Raises**: `MongoConnectionException(CONF_INVALID)` if config is absent.

---

#### `await register_models(additional_models, *, env_restriction=True) → None`

Dynamically register additional Beanie models after startup.
Primarily for **dev/test** workflows (e.g., registering fixture models).

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `additional_models` | `list[type]` | — | New `Document` subclasses to register |
| `env_restriction` | `bool` | `True` | If `True`, blocks in production (`ENVIRONMENT` env var must be `dev`/`development`/`test`/`testing`) |

**Behaviour:**

- Duplicate models (already registered) are silently skipped
- Reinitializes Beanie with the full model list (existing + new)
- Rolls back on failure (removes newly added models from internal list)

**Raises:**

| Exception | Trigger |
|-----------|---------|
| `MongoConnectionException` | Called before `init()` |
| `MongoODMException(CONF_INVALID)` | Called in production with `env_restriction=True` |
| `MongoODMException(ODM_INIT_FAIL)` | Beanie re-init failed |

```python
# Dev/test only
await connector.register_models([TestFixtureDoc], env_restriction=True)

# Force registration regardless of environment (use with care)
await connector.register_models([SomeDoc], env_restriction=False)
```

---

#### `close() → None`

Graceful shutdown. Closes the Motor client and resets singleton state.
Safe to call multiple times (no-op if already closed).

```python
connector.close()
# Connector is now in uninitialized state — init() can be called again
```

---

## Extending — `AbstractNoSQLConnector`

**Module**: `daolib.drivers.nosql.connector`

The abstract interface `MongoConnector` implements.
You always extend `MongoConnector` (not this ABC directly).

**Contract you must fulfil:**

```python
class AbstractNoSQLConnector(ABC):
    @abstractmethod
    def read_and_load_config(self) -> NoSQLConnectionEntry: ...
    # All other methods are implemented by MongoConnector
```

**Common implementation patterns:**

```python
# From environment variables
class EnvMongoConnector(MongoConnector):
    def read_and_load_config(self) -> NoSQLConnectionEntry:
        return NoSQLConnectionEntry(
            username=os.environ["MONGO_USER"],
            password=os.environ["MONGO_PASS"],
            host=os.environ["MONGO_HOST"],
            database=os.environ["MONGO_DB"],
            use_srv=os.getenv("MONGO_SRV", "false").lower() == "true",
        )

# From YAML file
class YamlMongoConnector(MongoConnector):
    def __init__(self, config_path: str, **kwargs):
        super().__init__(**kwargs)
        self._config_path = config_path

    def read_and_load_config(self) -> NoSQLConnectionEntry:
        import yaml
        with open(self._config_path) as f:
            data = yaml.safe_load(f)["mongodb"]
        return NoSQLConnectionEntry(**data)
```

---

## Driver — `MongoDriver`

**Module**: `daolib.drivers.nosql.mongo_driver`

Low-level Motor client factory. You typically never use this directly —
`MongoConnector` manages it internally.

```python
MongoDriver(
    config: NoSQLConnectionEntry,
    *,
    extra_client_kwargs: dict | None = None,
    enable_query_logging: bool = False,
)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `config` | `NoSQLConnectionEntry` | — | Connection parameters |
| `extra_client_kwargs` | `dict \| None` | `None` | Extra kwargs forwarded to `AsyncIOMotorClient` (e.g., replica set, auth source) |
| `enable_query_logging` | `bool` | `False` | Registers `QueryLogger` PyMongo listener — logs every command at DEBUG level |

**Methods:**

| Method | Returns | Description |
|--------|---------|-------------|
| `connect()` | `AsyncIOMotorClient` | Creates and returns Motor client. Idempotent. |
| `disconnect()` | `None` | Closes client safely. |

**`enable_query_logging`**: Attaches a `CommandListener` to PyMongo that emits
`mongo.query` structured log events at `DEBUG` level for every command.
Hashes command names (SHA-256, 16 chars) per logging standard §6.2.4.

---

## DAO Layer

There is no `BaseMongoDaо` class. **Beanie `Document` subclasses are your DAOs.**

After `init()`, Beanie models are globally available — no connection passing,
no decorators, no factory lookup.

```python
from beanie import Document, Indexed
from pydantic import Field
from datetime import datetime


class Order(Document):
    user_id: str
    total: float
    status: str = "pending"
    created_at: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "orders"           # collection name
        indexes = ["user_id"]     # simple index declaration


# CRUD — all Beanie, no daolib wrapper needed
await Order(user_id="u123", total=99.99).insert()
order = await Order.find_one(Order.user_id == "u123")
await order.set({Order.status: "shipped"})
orders = await Order.find(Order.status == "pending").to_list()
await order.delete()
```

**Beanie reference**: <https://beanie-odm.dev>

---

## Error Handling

**Module**: `daolib.exceptions`

All errors inherit from `DaoException(err_code, msg, original_exception)`.

```python
from daolib.exceptions import MongoConnectionException, MongoODMException, DaoException
from daolib.constants import InfraErrorCode

try:
    await connector.init()
except MongoConnectionException as e:
    print(e.err_code)            # InfraErrorCode.NET_TIMEOUT
    print(e.msg)                 # "Connection Timeout"
    print(e.original_exception)  # ServerSelectionTimeoutError(...)
except MongoODMException as e:
    print(e.err_code)            # InfraErrorCode.ODM_INIT_FAIL
```

**Error code ranges:**

| Range | Class | Triggers |
|-------|-------|---------|
| `1000–1999` | `MongoConnectionException` | Config/validation errors |
| `2000–2999` | `MongoConnectionException` | Network errors (timeout, unreachable, DNS) |
| `3000–3999` | `MongoConnectionException` | Auth errors (bad creds, forbidden) |
| `4000–4999` | `MongoODMException` | ODM errors (Beanie init, validation) |
| `9999` | `MongoConnectionException` | Unknown/unexpected fatal errors |

**Key error codes:**

| Code | Name | Meaning |
|------|------|---------|
| `1001` | `CONF_INVALID` | Bad URI, missing field, or invalid config |
| `2001` | `NET_UNREACHABLE` | Host unreachable or ping failed |
| `2002` | `NET_TIMEOUT` | `ServerSelectionTimeoutError` |
| `2003` | `NET_DNS_FAILURE` | SRV DNS lookup failed |
| `3001` | `AUTH_FAILURE` | Wrong username/password |
| `3002` | `AUTH_FORBIDDEN` | Creds OK, but no access to database |
| `4001` | `ODM_INIT_FAIL` | Beanie model registry failed |
| `4003` | `DATA_VALIDATION` | Schema validation error |

---

## Constants & Enums

**Module**: `daolib.constants`

### `Constants.DatabaseType`

```python
from daolib.constants import Constants

Constants.DatabaseType.MONGODB        # "mongodb"
Constants.DatabaseType.MONGODB.schema         # "mongodb://"
Constants.DatabaseType.MONGODB.default_port   # 27017
```

### `InfraErrorCode`

Stable integer codes surfaced in exceptions and structured logs.

```python
from daolib.constants import InfraErrorCode

InfraErrorCode.NET_TIMEOUT    # 2002
InfraErrorCode.AUTH_FAILURE   # 3001
InfraErrorCode.ODM_INIT_FAIL  # 4001
```

### `LogEvent` (NoSQL subset)

Events emitted during the connection lifecycle. Populate `event.action` in logs.

| Enum Member | Value | When Emitted |
|-------------|-------|-------------|
| `MONGO_INIT` | `"mongo.init"` | Client creation + connection established |
| `MONGO_PING` | `"mongo.ping"` | Admin ping succeeded/failed |
| `MONGO_ODM_INIT` | `"mongo.odm.init"` | Beanie `init_beanie()` called |
| `MONGO_QUERY` | `"mongo.query"` | Per-command (only when `enable_query_logging=True`) |
| `MONGO_CLOSE` | `"mongo.close"` | `close()` called |

---

## Full Integration Example

### FastAPI + Beanie

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from beanie import Document
from daolib.drivers.nosql.config import NoSQLConnectionEntry
from daolib.drivers.nosql.mongo_connector import MongoConnector
from daolib.exceptions import MongoConnectionException
import os


class Product(Document):
    name: str
    price: float

    class Settings:
        name = "products"


class AppConnector(MongoConnector):
    def read_and_load_config(self) -> NoSQLConnectionEntry:
        return NoSQLConnectionEntry(
            username=os.environ["MONGO_USER"],
            password=os.environ["MONGO_PASS"],
            host=os.environ["MONGO_HOST"],
            database=os.environ["MONGO_DB"],
            use_srv=True,   # Atlas
            use_ssl=True,
            max_pool_size=100,
            server_selection_timeout_ms=3000,
        )


connector = AppConnector(document_models=[Product])


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connector.init()   # startup — raises on failure
    yield
    connector.close()        # shutdown


app = FastAPI(lifespan=lifespan)


@app.get("/products/{name}")
async def get_product(name: str):
    product = await Product.find_one(Product.name == name)
    return product or {"error": "not found"}


@app.post("/products")
async def create_product(name: str, price: float):
    product = await Product(name=name, price=price).insert()
    return {"id": str(product.id)}
```

### Atlas (SRV) Configuration

```python
NoSQLConnectionEntry(
    username="atlas_user",
    password="secret",
    host="cluster0.abc12.mongodb.net",  # no port for SRV
    database="mydb",
    use_srv=True,    # → mongodb+srv://
    use_ssl=True,    # Atlas requires TLS
)
```

### Raw Motor (without Beanie)

```python
# Skip document_models entirely
connector = AppConnector()
await connector.init()

db = connector.get_database()
docs = await db["raw_collection"].find({"active": True}).to_list(length=100)
```

### Dev/Test Model Registration

```python
class TestFixture(Document):
    value: str
    class Settings:
        name = "test_fixtures"

# Only works in dev/test environments (ENVIRONMENT env var)
await connector.register_models([TestFixture], env_restriction=True)
```
