// Main-thread side of the encoding worker.
//
// The page never parses, encodes or tokenises: it posts a request and waits for the
// worker's answer. Requests are numbered so a late reply to a superseded request cannot
// overwrite a newer result on screen.
import EncodeWorker from '../workers/encode.worker?worker';
import type { EncodeRequest, ErrorMessage, OptimizeResultMessage, WorkerResponse } from './workerTypes';

export type EncodeReply = OptimizeResultMessage | ErrorMessage;

export class EncoderClient {
  private worker: Worker;
  private nextId = 1;
  private latestId = 0;
  private pending = new Map<number, (msg: EncodeReply) => void>();

  constructor() {
    this.worker = new EncodeWorker();
    this.worker.onmessage = (e: MessageEvent<WorkerResponse>) => {
      const msg = e.data;
      if (msg.type !== 'result') return;
      // Ignore a reply to a request that has been superseded.
      if (msg.id < this.latestId) return;
      const resolve = this.pending.get(msg.id);
      this.pending.delete(msg.id);
      if (resolve) resolve(msg);
    };
  }

  /** Send a request and resolve with its reply. */
  send(req: EncodeRequest): Promise<EncodeReply | null> {
    if (req.type === 'warmup') {
      this.worker.postMessage(req);
      return Promise.resolve(null);
    }
    const id = this.nextId++;
    this.latestId = id;
    this.worker.postMessage({ ...req, id });
    return new Promise(resolve => {
      this.pending.set(id, resolve);
    });
  }

  dispose() {
    this.worker.terminate();
    this.pending.clear();
  }
}