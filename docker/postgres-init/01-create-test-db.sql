-- Se ejecuta solo la primera vez que se crea el volumen de PostgreSQL.
-- Base separada para los tests, que se borra y recrea en cada corrida.
CREATE DATABASE miru_test;
