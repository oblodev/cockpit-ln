/*
    90_reader_user.sql
    Read-only database user for the API: cockpit_reader, only SELECT on the
    schemas rpt and qa - nothing else (no stg, core, dim, etl, no writing).
    The views read the underlying tables via ownership chaining (all objects
    belong to dbo), so the user needs no rights on the tables themselves.

    The password is never in this file. The caller passes it as a parameter into
    the session context before running the script (loader/deploy_azure.py:
    sp_set_session_context N'reader_password'). Without a password - e.g. in
    scripts/db-init.sh - the user is neither created nor changed.

    Idempotent: creates the user if it is missing, otherwise sets the password
    again; the GRANTs can be repeated.
    - Azure SQL Database (EngineEdition 5): contained database user with password,
      no login in master needed (the API connects directly to the database).
    - Local SQL Server: server login + database user (for local tests only).
*/

USE DatenCockpit;
GO

DECLARE @password nvarchar(128) = CAST(SESSION_CONTEXT(N'reader_password') AS nvarchar(128));
IF @password IS NULL OR @password = N''
BEGIN
    PRINT N'90_reader_user.sql: kein Passwort übergeben - cockpit_reader wird nicht angelegt oder geändert.';
    RETURN;
END;

-- the password as T-SQL string literal (quotes doubled), only inside dynamic SQL
DECLARE @literal nvarchar(300) = N'N''' + REPLACE(@password, N'''', N'''''') + N'''';

IF CAST(SERVERPROPERTY('EngineEdition') AS int) = 5
BEGIN
    IF DATABASE_PRINCIPAL_ID(N'cockpit_reader') IS NULL
        EXEC (N'CREATE USER cockpit_reader WITH PASSWORD = ' + @literal + N';');
    ELSE
        EXEC (N'ALTER USER cockpit_reader WITH PASSWORD = ' + @literal + N';');
END
ELSE
BEGIN
    IF SUSER_ID(N'cockpit_reader') IS NULL
        EXEC (N'CREATE LOGIN cockpit_reader WITH PASSWORD = ' + @literal
              + N', DEFAULT_DATABASE = DatenCockpit, CHECK_POLICY = ON;');
    ELSE
        EXEC (N'ALTER LOGIN cockpit_reader WITH PASSWORD = ' + @literal + N';');
    IF DATABASE_PRINCIPAL_ID(N'cockpit_reader') IS NULL
        EXEC (N'CREATE USER cockpit_reader FOR LOGIN cockpit_reader;');
END;
PRINT N'90_reader_user.sql: cockpit_reader angelegt bzw. Passwort gesetzt.';
GO

-- Exactly these two rights (plus CONNECT, which every user has).
IF DATABASE_PRINCIPAL_ID(N'cockpit_reader') IS NOT NULL
BEGIN
    GRANT SELECT ON SCHEMA::rpt TO cockpit_reader;
    GRANT SELECT ON SCHEMA::qa TO cockpit_reader;
END;
GO
