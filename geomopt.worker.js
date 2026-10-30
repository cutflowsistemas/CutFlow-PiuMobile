// Worker do otimizador de geometria: recebe {parts:[{rings, at}], cfg}, devolve {parts, report} (ou {err}).
import { optimizeParts } from './geomopt.js';
self.onmessage = e => {
  try { self.postMessage(optimizeParts(e.data.parts, e.data.cfg)); }
  catch (x) { self.postMessage({ err: String((x && x.message) || x) }); }
};
