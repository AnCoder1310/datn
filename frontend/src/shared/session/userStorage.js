/**
 * Browser storage that belongs to one signed-in person.
 *
 * Anything here may hold customer details or conversation text, so it is wiped whenever a session
 * ends (logout, password change, a session the server rejected) and before a new sign-in. Pure UI
 * preferences, such as table columns or the practice-room layout, are not listed and survive.
 */
export const COPILOT_CHAT_PREFIX = 'vinfast_copilot_chat_';
export const COPILOT_ACTIVE_SESSION_KEY = 'copilot_active_session_id';
export const SALES_WORKSPACE_PREFIX = 'sales-workspace:v1:';
export const PROFILE_DETAILS_PREFIX = 'vinfast_profile_custom:';

const PERSONAL_PREFIXES = [COPILOT_CHAT_PREFIX, SALES_WORKSPACE_PREFIX, PROFILE_DETAILS_PREFIX];
const PERSONAL_KEYS = [COPILOT_ACTIVE_SESSION_KEY];

export function isPersonalStorageKey(key) {
  return PERSONAL_KEYS.includes(key) || PERSONAL_PREFIXES.some((prefix) => key.startsWith(prefix));
}

function clearStore(store) {
  if (!store) return;
  try {
    const keys = [];
    for (let index = 0; index < store.length; index += 1) {
      const key = store.key(index);
      if (key && isPersonalStorageKey(key)) keys.push(key);
    }
    keys.forEach((key) => store.removeItem(key));
  } catch {
    // Storage can be disabled (private mode, quota); there is then nothing to clear.
  }
}

export function clearPersonalStorage(stores = [globalThis.localStorage, globalThis.sessionStorage]) {
  stores.forEach(clearStore);
}
