/** Highlights the [1] style references that link an answer to its sources. */
export function CitedText({ text }: { text: string }) {
  return <p>{text.split(/(\[\d{1,2}\])/g).map((part, index) => index % 2 ? <mark key={index}>{part}</mark> : part)}</p>;
}
