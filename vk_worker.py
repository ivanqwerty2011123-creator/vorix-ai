"""Run the opt-in draft worker; separate process preferred, embedded pilot optional."""
import argparse
import logging
import os
import signal
import threading
import app as service

def enabled():
    return (not service.maintenance_enabled() and bool(service.DATABASE_URL) and service.vk_multi_queue_enabled()
            and os.getenv('VK_MULTI_DRAFTS_ENABLED') == '1')

def run(stop, once=False, process=None, heartbeat=None):
    if not enabled():
        return 'disabled'
    # Refuse to start without a valid vault.
    service.vk_vault()
    process = process or service.vk_draft_once
    heartbeat = heartbeat or service.vk_worker_heartbeat
    errors = 0
    while not stop.is_set():
        if not enabled():
            heartbeat('stopped')
            return 'disabled'
        try:
            heartbeat('running')
            status = process()
            errors = 0
            heartbeat('error' if status=='retry' else 'running')
        except Exception:
            errors += 1
            status = 'error'
            logging.warning('Veltrix draft worker cycle failed')
            try:
                heartbeat('error')
            except Exception:
                pass
        if once:
            heartbeat('stopped')
            return status
        if status == 'disabled':
            heartbeat('stopped')
            return status
        delay = min(60, 2 ** min(errors, 6)) if errors else (0.25 if status == 'drafted' else 3)
        stop.wait(delay)
    heartbeat('stopped')
    return 'stopped'

def main():
    parser = argparse.ArgumentParser(description='Veltrix draft-only worker')
    parser.add_argument('--once',action='store_true')
    args=parser.parse_args()
    stop=threading.Event()
    for sig in (signal.SIGTERM,signal.SIGINT):
        signal.signal(sig,lambda *_:stop.set())
    status=run(stop,args.once)
    print('Veltrix draft worker:',status,flush=True)
    return 1 if status in ('disabled','error','retry') else 0

if __name__ == '__main__':
    raise SystemExit(main())
