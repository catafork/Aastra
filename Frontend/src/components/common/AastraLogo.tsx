import { useState } from 'react';
import { useTheme } from '../../context/ThemeContext';

const WHITE_LOGO_SRC = '/assets/aistudio/Aastra__White__464609c2.png';
const DARK_LOGO_SRC = '/assets/aistudio/Aastra__dark__e36aea52.png';

interface AastraLogoProps {
  /**
   * 'auto' uses white logo in dark theme and dark logo in light theme.
   * 'dark' forces white logo (for dark image overlays / gradients).
   * 'light' forces dark logo (for guaranteed light surfaces).
   */
  surface?: 'auto' | 'dark' | 'light';
  /** Height in pixels — width scales automatically to keep proportions crisp. */
  height?: number;
  className?: string;
  alt?: string;
}

export function AastraLogo({
  surface = 'auto',
  height = 30,
  className = '',
  alt = 'AASTRA',
}: AastraLogoProps) {
  const { resolvedTheme } = useTheme();
  const [imgFailed, setImgFailed] = useState(false);

  const useWhite =
    surface === 'dark' ? true : surface === 'light' ? false : resolvedTheme === 'dark';

  const logoSrc = useWhite ? WHITE_LOGO_SRC : DARK_LOGO_SRC;
  const ink = useWhite ? '#ffffff' : '#0c222a';

  return (
    <span className={`inline-flex items-center shrink-0 select-none ${className}`}>
      {!imgFailed ? (
        <img
          src={logoSrc}
          alt={alt}
          referrerPolicy="no-referrer"
          onError={() => setImgFailed(true)}
          style={{ height: `${height}px`, width: 'auto' }}
          className="block object-contain shrink-0"
        />
      ) : (
        <span
          role="img"
          aria-label={alt}
          style={{
            width: `${height}px`,
            height: `${height}px`,
            borderColor: ink,
          }}
          className="inline-flex items-center justify-center rounded-md border-2 shrink-0"
        >
          <span
            style={{ backgroundColor: '#cdfa2e' }}
            className="block w-2 h-2 rounded-xs"
          />
        </span>
      )}
    </span>
  );
}
