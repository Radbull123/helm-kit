// The key the app's frame provides its hover card reader under; a part that finds none draws plain links and reads nothing.
import type { Component, InjectionKey } from 'vue';

export const HOVER_CARD_READER: InjectionKey<Component | null> = Symbol('hover card reader');
