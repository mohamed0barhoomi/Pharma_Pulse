-- PharmaPulse: read-only user. tools/setup_database.py does this for you; run this file by hand only if you created the databases yourself.
-- Creates a read-only database user for the website. It has no login and no password:
-- the site connects with Windows authentication, then switches to this user (EXECUTE AS),
-- so every query the site or Rafik runs can only SELECT. No business table is changed.
-- To undo: DROP USER pharma_web_reader; in each of the three databases.
DECLARE @db sysname, @sql nvarchar(max);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT name FROM sys.databases WHERE name IN ('DW_Sale_Vente','DW_Payment','SA_DB_Pharma');
OPEN c; FETCH NEXT FROM c INTO @db;
WHILE @@FETCH_STATUS = 0
BEGIN
  SET @sql = N'USE ' + QUOTENAME(@db) + N';
    IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = ''pharma_web_reader'')
      CREATE USER pharma_web_reader WITHOUT LOGIN;
    ALTER ROLE db_datareader ADD MEMBER pharma_web_reader;
    DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE TO pharma_web_reader;';
  EXEC sp_executesql @sql;
  PRINT @db + ': read-only user ready';
  FETCH NEXT FROM c INTO @db;
END
CLOSE c; DEALLOCATE c;
