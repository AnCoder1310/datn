import { existsSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { fileURLToPath } from 'node:url';
import { transformSync } from 'esbuild';

// Component markup tests need JSX transformation, while Next.js handles styles in the browser.
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith('.') && context.parentURL?.startsWith('file:')) {
      for (const extension of ['.js', '.jsx']) {
        const candidate = new URL(specifier + extension, context.parentURL);
        if (existsSync(candidate)) return nextResolve(candidate.href, context);
      }
    }
    return nextResolve(specifier, context);
  },
  load(url, context, nextLoad) {
    if (url.endsWith('.css')) {
      return { format: 'module', source: '', shortCircuit: true };
    }
    if (url.endsWith('.jsx')) {
      const result = nextLoad(url, { ...context, format: 'module' });
      const { code } = transformSync(result.source.toString(), {
        loader: 'jsx',
        jsx: 'automatic',
        sourcefile: fileURLToPath(url),
        sourcemap: 'inline',
      });
      return { ...result, source: code };
    }
    return nextLoad(url, context);
  },
});
