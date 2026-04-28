"""NoSQL DAO layer.

There is no base DAO class for MongoDB. Beanie ``Document`` subclasses
are the DAO — ``init_beanie()`` binds them globally at startup via
``MongoConnector.init()``, so no per-method connection injection is needed.
"""
