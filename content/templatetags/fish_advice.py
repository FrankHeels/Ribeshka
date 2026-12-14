"""Link product cards back to the matching answer without another catalog query."""

from django import template

from content.fish_guide import SECTIONS


register = template.Library()
_ANSWERS = {
    name: {"anchor": anchor, "question": question}
    for anchor, question, _, examples in SECTIONS
    for name in examples
}


@register.simple_tag
def fish_advice(product_name):
    return _ANSWERS.get(product_name)
