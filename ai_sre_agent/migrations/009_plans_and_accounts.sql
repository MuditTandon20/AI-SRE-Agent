-- Paid plans, self-serve sign-up, and account controls for hosted workspaces.
--
-- The hosted API login (sre_tenant) can start a checkout but cannot grant itself a plan:
-- paid_until changes only through apply_subscription_event, which the API calls after it
-- has verified the payment provider's signature.

-- Changing a password raises session_version, which ends every older console session.
ALTER TABLE members ADD COLUMN session_version INTEGER NOT NULL DEFAULT 1;

-- Workspaces created from an invite keep the limits they were promised.
ALTER TABLE workspaces ADD COLUMN base_plan TEXT NOT NULL DEFAULT 'invited'
    CHECK (base_plan IN ('free', 'invited'));
GRANT SELECT (base_plan) ON workspaces TO sre_tenant;

-- Investigations per calendar month (UTC). Kept apart from the runs themselves, which each
-- plan's retention removes.
CREATE TABLE workspace_usage (
    workspace_id BIGINT NOT NULL
        DEFAULT nullif(current_setting('app.workspace_id', true), '')::bigint
        REFERENCES workspaces(id) ON DELETE CASCADE,
    month DATE NOT NULL DEFAULT date_trunc('month', now() AT TIME ZONE 'UTC')::date,
    runs INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (workspace_id, month)
);
INSERT INTO workspace_usage (workspace_id, runs)
    SELECT workspace_id, count(*) FROM investigations
    WHERE mode = 'provided' AND created_at >= date_trunc('month', now(), 'UTC')
    GROUP BY workspace_id;
ALTER TABLE workspace_usage ENABLE ROW LEVEL SECURITY;
CREATE POLICY workspace_read ON workspace_usage FOR SELECT USING (app_can_see(workspace_id));
CREATE POLICY workspace_insert ON workspace_usage FOR INSERT
    WITH CHECK (app_can_change(workspace_id));
CREATE POLICY workspace_update ON workspace_usage FOR UPDATE
    USING (app_can_change(workspace_id)) WITH CHECK (app_can_change(workspace_id));
GRANT SELECT, INSERT, UPDATE ON workspace_usage TO sre_tenant;

CREATE TABLE subscriptions (
    id TEXT PRIMARY KEY CHECK (length(id) BETWEEN 5 AND 64),
    workspace_id BIGINT NOT NULL
        DEFAULT nullif(current_setting('app.workspace_id', true), '')::bigint
        REFERENCES workspaces(id) ON DELETE CASCADE,
    plan TEXT NOT NULL CHECK (plan IN ('pro', 'team')),
    status TEXT NOT NULL DEFAULT 'created',
    checkout_url TEXT NOT NULL,
    paid_until TIMESTAMPTZ,
    last_event_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX subscriptions_workspace ON subscriptions(workspace_id, created_at DESC);
ALTER TABLE subscriptions ENABLE ROW LEVEL SECURITY;
CREATE POLICY workspace_read ON subscriptions FOR SELECT USING (app_can_see(workspace_id));
CREATE POLICY workspace_insert ON subscriptions FOR INSERT
    WITH CHECK (app_can_change(workspace_id));
GRANT SELECT ON subscriptions TO sre_tenant;
GRANT INSERT (id, plan, checkout_url) ON subscriptions TO sre_tenant;

-- Events can arrive twice or out of order: paid time only ever extends, and an older event
-- never overwrites a newer status. Returns NULL for a subscription we did not create.
CREATE FUNCTION apply_subscription_event(
    p_id TEXT, p_status TEXT, p_paid_until TIMESTAMPTZ, p_event_at TIMESTAMPTZ
) RETURNS BIGINT LANGUAGE sql SECURITY DEFINER SET search_path FROM CURRENT AS $$
    UPDATE subscriptions SET
        status = CASE WHEN last_event_at IS NULL OR p_event_at >= last_event_at
                      THEN p_status ELSE status END,
        paid_until = CASE WHEN p_paid_until IS NULL THEN paid_until
                          ELSE greatest(paid_until, p_paid_until) END,
        last_event_at = greatest(last_event_at, p_event_at)
    WHERE id = p_id RETURNING workspace_id
$$;

CREATE FUNCTION member_session(p_workspace BIGINT, p_username TEXT) RETURNS INTEGER
LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
    SELECT session_version FROM members
    WHERE workspace_id = p_workspace AND username = p_username
$$;

-- These two act only on the workspace the transaction is already limited to.
CREATE FUNCTION change_password(p_workspace BIGINT, p_username TEXT, p_password TEXT)
RETURNS INTEGER LANGUAGE sql SECURITY DEFINER SET search_path FROM CURRENT AS $$
    UPDATE members SET password_hash = p_password, session_version = session_version + 1,
        failed_logins = 0, locked_until = NULL
    WHERE workspace_id = p_workspace AND username = p_username
        AND workspace_id = nullif(current_setting('app.workspace_id', true), '')::bigint
    RETURNING session_version
$$;

-- Removes the workspace and, through its foreign keys, everything stored for it.
CREATE FUNCTION delete_workspace(p_workspace BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $$
BEGIN
    DELETE FROM workspaces WHERE id = p_workspace AND id <> 1
        AND id = nullif(current_setting('app.workspace_id', true), '')::bigint;
    RETURN FOUND;
END
$$;

-- Returns NULL once the day's sign-ups are used up. A taken username raises
-- unique_violation and nothing is kept.
CREATE FUNCTION open_signup(p_username TEXT, p_password TEXT, p_name TEXT, p_per_day INTEGER)
RETURNS BIGINT LANGUAGE plpgsql SECURITY DEFINER SET search_path FROM CURRENT AS $$
DECLARE
    created BIGINT;
BEGIN
    PERFORM pg_advisory_xact_lock(7824601006);
    IF (SELECT count(*) FROM workspaces WHERE base_plan = 'free'
            AND created_at > now() - interval '1 day') >= p_per_day THEN
        RETURN NULL;
    END IF;
    INSERT INTO workspaces (name, base_plan) VALUES (p_name, 'free') RETURNING id INTO created;
    INSERT INTO members (username, workspace_id, password_hash)
        VALUES (p_username, created, p_password);
    RETURN created;
END
$$;

DO $$
DECLARE
    fn TEXT;
BEGIN
    FOREACH fn IN ARRAY ARRAY[
        'apply_subscription_event(text,text,timestamptz,timestamptz)',
        'member_session(bigint,text)', 'change_password(bigint,text,text)',
        'delete_workspace(bigint)', 'open_signup(text,text,text,integer)'
    ] LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', fn);
        EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO sre_tenant', fn);
    END LOOP;
END $$;
