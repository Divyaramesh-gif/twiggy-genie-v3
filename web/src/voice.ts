/** Voice in and out with the browser's own speech engines. No audio passes through our server. */
type Rec = { lang: string; interimResults: boolean; start(): void; stop(): void; onresult: (e: any) => void; onend: () => void; onerror: (e: any) => void };
const Ctor = (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition;
export const canListen = !!Ctor;
export const canSpeak = "speechSynthesis" in window;

export function listen(onText: (text: string, final: boolean) => void, onEnd: (problem?: string) => void): () => void {
  const r: Rec = new Ctor();
  r.lang = "en-IN";
  r.interimResults = true;
  let problem: string | undefined;
  r.onresult = e => {
    const res = [...e.results];
    onText(res.map((x: any) => x[0].transcript).join(""), res.every((x: any) => x.isFinal));
  };
  r.onerror = e => {
    problem = e.error === "not-allowed" ? "Allow the microphone in your browser to speak your order."
      : e.error === "no-speech" ? "Didn't hear anything. Tap the mic and try again." : "Voice isn't working right now. Type instead.";
  };
  r.onend = () => onEnd(problem);
  r.start();
  return () => r.stop();
}
export function speak(text: string) {
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/₹\s?/g, "rupees ").replace(/[*_#`]/g, ""));
  u.lang = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN";
  speechSynthesis.speak(u);
}
export const hush = () => canSpeak && speechSynthesis.cancel();
