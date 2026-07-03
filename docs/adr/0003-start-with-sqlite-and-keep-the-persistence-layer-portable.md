# Start with SQLite and keep the persistence layer portable

The first version will store mail service data in SQLite because the project needs a simple standalone reference implementation. The code should use a persistence abstraction such as SQLAlchemy so a later project integration can move to PostgreSQL without reshaping every API and domain object.

## Considered Options

- SQLite only with direct SQL calls
- PostgreSQL from the beginning
- SQLite first with a portable persistence layer

## Consequences

SQLite keeps local setup small, while the schema and data access patterns should avoid SQLite-only assumptions where practical.
