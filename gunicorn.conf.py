"""Initialize PostgreSQL schema before a Gunicorn worker accepts traffic."""

def post_worker_init(worker):
    import app as service
    import os
    target_active=os.getenv('VELTRIX_DATABASE_BACKEND','render').strip()=='supabase'
    if service.maintenance_enabled():
        worker.log.info('Veltrix: maintenance mode; application writers disabled')
        if target_active:
            worker.log.info('Veltrix: target selected; migration disabled')
        elif os.getenv('VELTRIX_MIGRATION_COPY')=='1':
            from migration_copy import configured_copy
            worker.log.info('Veltrix: migration staging %s',configured_copy())
        elif os.getenv('VELTRIX_TARGET_DATABASE_URL'):
            from migration_preflight import configured_check
            worker.log.info('Veltrix: migration preflight %s',configured_check())
        return
    if not service.DATABASE_URL:
        worker.log.warning('Veltrix: PostgreSQL not configured')
        return
    try:
        service.schema()
        with service.tx() as c:
            service.sql(c,'SELECT 1 FROM veltrix_vk_communities LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_vk_inbox LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_subscriptions LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_sandbox_orders LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_worker_health LIMIT 1')
        worker.log.info('Veltrix: PostgreSQL schema verified')
    except Exception:
        worker.log.error('Veltrix: PostgreSQL schema initialization failed')
        raise RuntimeError('Veltrix database not ready') from None
    # Smoke fixture is opt-in and does not contain customer data or a VK token.
    if os.getenv('VK_MULTI_SMOKE_ID') is not None:
        try:
            if service.vk_smoke_seed():
                worker.log.info('Veltrix: synthetic draft fixture queued')
        except Exception:
            worker.log.warning('Veltrix: synthetic draft fixture could not be queued')
    # Read-only migration probe, never changes the active database.
    if not target_active and os.getenv('VELTRIX_TARGET_DATABASE_URL'):
        from migration_preflight import configured_check
        worker.log.info('Veltrix: migration preflight %s',configured_check())
    start_embedded_worker(worker)

def start_embedded_worker(worker):
    import os
    if os.getenv('VK_MULTI_EMBEDDED_WORKER_ENABLED')!='1':
        return
    import threading
    import vk_worker
    if not vk_worker.enabled():
        worker.log.warning('Veltrix: embedded draft worker disabled by safety gates')
        return
    stop=threading.Event()
    def process():
        # A session-scoped PostgreSQL advisory lock prevents overlapping
        # embedded runners during deployments. A new worker waits for the old.
        import app as service
        while not stop.is_set() and vk_worker.enabled():
            try:
                with service.db() as conn:
                    locked=service.sql(conn,'SELECT pg_try_advisory_lock(?)',(748123089,)).fetchone()[0]
                    conn.commit()
                    if locked:
                        try:
                            vk_worker.run(stop)
                        finally:
                            service.sql(conn,'SELECT pg_advisory_unlock(?)',(748123089,))
                            conn.commit()
                        return
            except Exception:
                worker.log.warning('Veltrix: embedded draft worker unavailable')
            stop.wait(10)
    thread=threading.Thread(target=process,name='veltrix-draft-pilot',daemon=True)
    worker.veltrix_draft_stop=stop
    worker.veltrix_draft_thread=thread
    thread.start()
    worker.log.info('Veltrix: embedded draft-only pilot requested')

def worker_exit(server,worker):
    stop=getattr(worker,'veltrix_draft_stop',None)
    thread=getattr(worker,'veltrix_draft_thread',None)
    if stop is not None:
        stop.set()
    if thread is not None:
        thread.join(timeout=3)
