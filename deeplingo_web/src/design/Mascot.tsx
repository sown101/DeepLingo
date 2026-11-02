import idle from "./assets/otter-idle.png";
import listen from "./assets/otter-listen.png";
import happy from "./assets/otter-happy.png";

const images = { idle, listen, happy };

export function Mascot({ state = "idle", className = "", alt = "" }: {
  state?: keyof typeof images; className?: string; alt?: string;
}) {
  return <img className={`dl-mascot-art ${className}`} src={images[state]} alt={alt} decoding="async" />;
}
