/*
    01_schema.sql
    Creates the database DatenCockpit and its five layer schemas.
    Idempotent: every object is created only if it does not exist yet,
    so the script can be run any number of times without errors.
*/

IF DB_ID(N'DatenCockpit') IS NULL
    CREATE DATABASE DatenCockpit;
GO

USE DatenCockpit;
GO

-- CREATE SCHEMA must be the only statement in its batch,
-- therefore it is wrapped in EXEC to allow the IF check.

-- stg: raw data exactly as delivered by the marketplaces and accounting (no cleaning)
IF SCHEMA_ID(N'stg') IS NULL
    EXEC (N'CREATE SCHEMA stg AUTHORIZATION dbo;');
GO

-- dim: master data (products, marketplaces, countries)
IF SCHEMA_ID(N'dim') IS NULL
    EXEC (N'CREATE SCHEMA dim AUTHORIZATION dbo;');
GO

-- etl: stored procedures that clean, deduplicate and unify the staging data
IF SCHEMA_ID(N'etl') IS NULL
    EXEC (N'CREATE SCHEMA etl AUTHORIZATION dbo;');
GO

-- rpt: KPI views used by the API and the dashboard
IF SCHEMA_ID(N'rpt') IS NULL
    EXEC (N'CREATE SCHEMA rpt AUTHORIZATION dbo;');
GO

-- qa: plausibility checks, one view per check with status green/yellow/red
IF SCHEMA_ID(N'qa') IS NULL
    EXEC (N'CREATE SCHEMA qa AUTHORIZATION dbo;');
GO
