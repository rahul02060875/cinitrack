/* Two-way link with Python.
   Python -> browser: Streamlit posts a "streamlit:render" message with our props.
   Browser -> Python: send() sets the component value, which reruns app.py.
   Events are queued and sent one at a time; Python answers each with `ack`, so
   quick clicks are never lost. */
const post = (type, extra) => window.parent.postMessage({ isStreamlitMessage: true, type, ...extra }, '*');
const queue = [];
let waiting = null, listener = () => {}, busy = () => {};

function flush() {
  if (waiting || !queue.length) return;
  waiting = queue.shift();
  if (!waiting.quiet) busy(true);
  const { quiet, ...event } = waiting;
  post('streamlit:setComponentValue', { dataType: 'json', value: event });
}

export function send(action, payload = {}, quiet = false) {
  // A newer seat selection or poll replaces an older one still in the queue.
  if (['seats', 'poll'].includes(action)) {
    const old = queue.findIndex(e => e.action === action);
    if (old >= 0) queue.splice(old, 1);
  }
  queue.push({ id: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`, action, payload, quiet });
  flush();
}
export const idle = () => !waiting && !queue.length;
/** Is an event of this kind still waiting for Python's answer? */
export const unanswered = action => [waiting, ...queue].some(e => e?.action === action);

export function connect(onRender, onBusy) {
  listener = onRender; busy = onBusy;
  // Streamlit marks the frame scrolling="no", which blocks the wheel, touch and keys. This page is the whole site, so it must scroll.
  window.frameElement?.setAttribute('scrolling', 'auto');
  window.focus();                                          // so Page Down and Space work without a click first
  window.addEventListener('message', ({ data, source }) => {
    if (source !== window.parent || data?.type !== 'streamlit:render') return;
    const props = data.args.props;
    if (waiting && props.ack === waiting.id) { waiting = null; busy(false); }
    listener(props);
    flush();
  });
  post('streamlit:componentReady', { apiVersion: 1 });
  post('streamlit:setFrameHeight', { height: window.innerHeight || 800 });
}
