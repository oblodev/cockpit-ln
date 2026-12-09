/*
    01_schema.sql
    Creates the database DatenCockpit and its six layer schemas.
    Idempotent: every object is created only if it does not exist yet,
    so the script can be run any number of times without errors.

    Local SQL Server (scripts/db-init.sh, sqlcmd starts in master): creates the
    database, switches to it with USE and sets the recovery model SIMPLE.
    Azure SQL Database (SERVERPROPERTY('EngineEdition') = 5, loader/deploy_azure.py):
    the database already exists (created in the portal) and the connection goes
    directly to it. CREATE DATABASE and SET RECOVERY are skipped; the deploy
    runner skips the batches that consist only of "USE DatenCockpit;", because
    Azure SQL cannot switch databases. Server-level statements run as dynamic
    SQL, so Azure never has to compile them.
*/

IF CAST(SERVERPROPERTY('EngineEdition') AS int) <> 5 AND DB_ID(N'DatenCockpit') IS NULL
    EXEC (N'CREATE DATABASE DatenCockpit;');
GO

USE DatenCockpit;
GO

-- Recovery model SIMPLE for the local database: locally there are no log backups,
-- and in FULL mode the transaction log is only truncated by a log backup, so the
-- log file would grow without limit with every data load.
-- Azure SQL Database manages recovery and backups itself (SET RECOVERY is not
-- supported there), hence the check for EngineEdition 5 (= Azure SQL Database).
IF CAST(SERVERPROPERTY('EngineEdition') AS int) <> 5
   AND (SELECT recovery_model_desc FROM sys.databases WHERE name = N'DatenCockpit') <> N'SIMPLE'
    EXEC (N'ALTER DATABASE DatenCockpit SET RECOVERY SIMPLE;');
GO

-- GENERATE_SERIES (dim.date in 03_model.sql) needs compatibility level 160
-- (SQL Server 2022). Local SQL Server 2022 databases have it by default; an
-- Azure SQL database created with an older default is raised to 160.
IF (SELECT compatibility_level FROM sys.databases WHERE name = DB_NAME()) < 160
    EXEC (N'ALTER DATABASE CURRENT SET COMPATIBILITY_LEVEL = 160;');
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

-- core: cleaned facts (typed, net and gross, without duplicates), built by etl from stg
IF SCHEMA_ID(N'core') IS NULL
    EXEC (N'CREATE SCHEMA core AUTHORIZATION dbo;');
GO

-- rpt: KPI views used by the API and the dashboard
IF SCHEMA_ID(N'rpt') IS NULL
    EXEC (N'CREATE SCHEMA rpt AUTHORIZATION dbo;');
GO

-- qa: plausibility checks, one view per check with status green/yellow/red
IF SCHEMA_ID(N'qa') IS NULL
    EXEC (N'CREATE SCHEMA qa AUTHORIZATION dbo;');
GO
