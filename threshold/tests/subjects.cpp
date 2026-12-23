#include "subject.hpp"

namespace subject
{

std::vector<Version> versions()
{
    return {{"classic", createClassic}, {"modern", createModern}};
}

} // namespace subject
